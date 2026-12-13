"""
test_pyword_parity.py - the old `@pyword` bridge and `foreign` must not have
two different object/documentation semantics.

Run with::

    python3 tests/test_pyword_parity.py
"""
from __future__ import annotations

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from arturo import Interpreter, pyword  # noqa: E402


class Box:
    def __init__(self, n: int):
        self.n = n


@pyword
def make_box() -> object:
    """make a live Python object
    print call 'make_box []"""
    return Box(7)


@pyword
def with_doc(x: str) -> str:
    """convert X
    ;; returns: :string
    ;; example: { print with_doc "hi" }
    """
    return x.upper()


def run(source: str) -> tuple:
    out = io.StringIO()
    interp = Interpreter(out=out)
    interp.exec(source)
    return out.getvalue(), interp


def test_unknown_python_object_is_not_stringified():
    out, interp = run("b: call 'make_box []\nprint type b\nprint b\\n")
    assert out == ":python\n7\n", out
    box = interp.get("b")
    assert box.kind == "python" and isinstance(box.data, Box), box


def test_python_doc_comments_are_structured_like_art_functions():
    _, interp = run("print with_doc \"hi\"")
    fn = interp.library.lookup("with_doc")
    assert fn.doc["description"] == "convert X", fn.doc
    assert fn.doc["example"] == ["print with_doc \"hi\""], fn.doc
    assert fn.doc["returns"] == [":string"], fn.doc
    assert ";;" not in " ".join(fn.doc["example"])


def test_pyword_and_foreign_share_the_object_type():
    out, interp = run(
        "import.library 'json!\n"
        "load: foreign \"json.loads\" [text :string] :any\n"
        "b: call 'make_box []\n"
        "d: load \"{\\\"a\\\": 1}\"\n"
        "print type b\nprint type d")
    assert out == ":python\n:dictionary\n", out


# ---------------------------------------------------------------------------
def main() -> int:
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"✓ {test.__name__}")
        except Exception as exc:  # pragma: no cover - reported below
            failed += 1
            print(f"✗ {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} @pyword parity checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
