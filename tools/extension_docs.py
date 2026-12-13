#!/usr/bin/env python3
"""Gate: every pyart extension function carries a signature and runnable examples.

The contract (docs/EXTENSION_PLAN.md §4) is Arturo's own ``;;`` data-comment
style, as used by arturo-blender's ``stdlib/*.art``::

    ;; description: « ...
    ;; options: [ ... ]
    ;; returns: :string
    ;; example: { ... }

Checks
------
1. New builtin words (``foreign``, ``callback``, and ``import``'s extension
   attributes) declare description / args / returns / example in ``info.get``.
2. Their inline examples run (reuses ``tools/examples_check.py``).
3. Every public function in ``examples/lib/**/*.py`` and ``examples/repl.py``
   has ``;; returns`` and at least one ``;; example``; each example runs.
4. Every ``function`` in ``examples/lib/*.art`` has ``;; returns`` /
   ``;; example``; each example runs.

Usage::

    python3 tools/extension_docs.py           # summary + failures
    python3 tools/extension_docs.py -v        # one line per check
"""
from __future__ import annotations

import io
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from arturo import Interpreter, reflection, values as V  # noqa: E402
from arturo.native import NativeState, arturo_doc, public_functions  # noqa: E402

NEW_WORDS = ("foreign", "callback", "import")
PY_FILES = sorted((ROOT / "examples" / "lib").rglob("*.py")) + [ROOT / "examples" / "repl.py"]
ART_FILES = sorted((ROOT / "examples" / "lib").rglob("*.art"))


def verbose() -> bool:
    return "-v" in sys.argv[1:]


def note(text: str) -> None:
    if verbose():
        print(text)


def check_builtin_metadata(fails: list) -> int:
    interp = Interpreter()
    checked = 0
    for word in NEW_WORDS:
        fn = interp.library.lookup(word)
        if fn is None:
            fails.append((word, "missing word"))
            continue
        doc = getattr(fn, "doc", None) or {}
        for field in ("description", "args", "returns", "example"):
            value = doc.get(field)
            if field == "args":
                value = getattr(fn, "param_types", None) or doc.get("args")
            if not value:
                fails.append((word, f"info.get is missing {field}"))
        info = reflection.metadata_for(word, word, fn).data
        if not info["example"].data:
            fails.append((word, "info.get has no example"))
        if word == "import" and "library" not in fn.attrs:
            fails.append((word, "info.get does not declare .library"))
        note(f"  {word}: {len(info['example'].data)} example(s), "
             f"{len(info['args'].data)} arg(s)")
        checked += 1
    return checked


def check_builtin_examples(fails: list) -> int:
    import examples_check as E

    # Only *pyart's* examples are ours to gate.  Upstream's `import` examples
    # reference the non-existent `dummy` package / sample files and are
    # documented as such upstream; skip those, keep `import.library`.
    cases = [case for case in E.collect()
             if case[0] in ("foreign", "callback")
             or (case[0] == "import" and "import.library" in case[2])]
    for name, index, message in E.run_all(cases):
        fails.append((f"{name}[{index}]", message))
    return len(cases)


def _load_module(path: Path):
    state = NativeState()
    return state.load_path(str(path), name="_pyart_gate_" + path.stem)


def _run(source: str) -> None:
    Interpreter(out=io.StringIO()).exec(source)


def check_python_files(fails: list) -> int:
    checked = 0
    for path in PY_FILES:
        if not path.exists():
            fails.append((str(path.relative_to(ROOT)), "missing example file"))
            continue
        try:
            module = _load_module(path)
        except Exception as exc:
            fails.append((str(path.relative_to(ROOT)), f"cannot load: {exc}"))
            continue
        functions = public_functions(module)
        if not functions:
            fails.append((str(path.relative_to(ROOT)), "no public functions"))
        for name, fn in functions.items():
            doc = arturo_doc(fn)
            if not doc.get("returns"):
                fails.append((f"{path.name}:{name}", "missing ;; returns"))
            examples = doc.get("example") or []
            if not examples:
                fails.append((f"{path.name}:{name}", "missing ;; example"))
            if not (getattr(fn, "__annotations__", {}) or doc.get("description")):
                fails.append((f"{path.name}:{name}", "no signature/description"))
            for index, example in enumerate(examples):
                # startup files are loaded through Interpreter, not a word
                if path.name == "repl.py":
                    try:
                        interp = Interpreter(out=io.StringIO())
                        interp.load_startup(str(path))
                        interp.exec(example)
                    except Exception as exc:
                        fails.append((f"{path.name}:{name}[{index}]", str(exc)))
                else:
                    try:
                        _run(f'import.library "{path}"!\n' + example)
                    except Exception as exc:
                        fails.append((f"{path.name}:{name}[{index}]", str(exc)))
                note(f"  {path.name}:{name}[{index}] {example.splitlines()[0][:60]}")
            checked += 1
    return checked


def check_art_files(fails: list) -> int:
    checked = 0
    for path in ART_FILES:
        text = path.read_text(encoding="utf-8")
        # one ;; data-comment block per function body
        blocks = re.findall(r"(?:^\s*;;.*\n)+", text, re.M)
        parsed = []
        for block in blocks:
            lines = [line.strip()[2:].strip() for line in block.strip().splitlines()]
            doc = reflection.parse_user_doc_comments(_doc_block(lines))
            parsed.append(doc)
        if not parsed:
            fails.append((str(path.relative_to(ROOT)), "no ;; doc comments"))
        for index, doc in enumerate(parsed):
            if not doc.get("returns"):
                fails.append((f"{path.name}:block{index}", "missing ;; returns"))
            examples = doc.get("example") or []
            if not examples:
                fails.append((f"{path.name}:block{index}", "missing ;; example"))
            for number, example in enumerate(examples):
                try:
                    _run(f'import "{path}"!\n' + example)
                except Exception as exc:
                    fails.append((f"{path.name}:block{index}[{number}]", str(exc)))
            checked += 1
    return checked


def _doc_block(lines):
    block = V.Block()
    block.doc_comments = lines
    return block


def main() -> int:
    fails: list = []
    builtins_checked = check_builtin_metadata(fails)
    examples_checked = check_builtin_examples(fails)
    py_checked = check_python_files(fails)
    art_checked = check_art_files(fails)
    total = builtins_checked + examples_checked + py_checked + art_checked
    for target, message in fails:
        print(f"  FAIL {target}: {message}")
    print(f"{total - len(fails)}/{total} extension documentation checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
