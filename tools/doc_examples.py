#!/usr/bin/env python3
"""
doc_examples.py - run the official Arturo documentation examples under pyart.

The two authoritative pages are vendored (byte-for-byte) under
tests/docpages/:

* in-a-nutshell.art - "Learn Arturo in 15 minutes" (a single ```arturo script)
* language.art       - the language reference (96 ```arturo fragments, run
                       cumulatively, in page order, sharing one interpreter)

Blocks that cannot run (documented Arturo sources show they would fail too,
or the feature is not ported yet, or the fragment depends on page context)
are listed in tests/docpages/overrides.json with an action and a reason.
Everything else MUST run cleanly - that is the gate.

Usage:
    python3 tools/doc_examples.py             # run both gates
    python3 tools/doc_examples.py nutshell    # just "in a nutshell"
    python3 tools/doc_examples.py language    # just the language reference
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCPAGES = os.path.join(ROOT, "tests", "docpages")
sys.path.insert(0, ROOT)

FENCE = re.compile(r"```arturo\n(.*?)```", re.S)


def _blocks(path):
    src = open(path).read()
    return FENCE.findall(src)


def _overrides(name):
    path = os.path.join(DOCPAGES, "overrides.json")
    data = json.load(open(path))
    return data.get(name, {})


def _run_source(src, cwd):
    from arturo import Interpreter

    interp = Interpreter()
    buf = io.StringIO()
    interp.context.out = buf
    prev_cwd = os.getcwd()
    try:
        os.chdir(cwd)
        interp.exec(src)
        return 0, buf.getvalue(), ""
    except Exception as e:  # noqa: BLE001 - report whatever the interpreter throws
        return 1, buf.getvalue(), f"{type(e).__name__}: {e}"
    finally:
        os.chdir(prev_cwd)


def run_nutshell():
    overrides = _overrides("in-a-nutshell.art")
    blocks = _blocks(os.path.join(DOCPAGES, "in-a-nutshell.art"))
    assert len(blocks) == 1, f"expected 1 block, got {len(blocks)}"
    src = blocks[0]
    skipped = []
    for i, line in enumerate(src.splitlines()):
        stripped = line.strip()
        for ov in overrides.get("lines", []):
            if ov["match"] in stripped:
                skipped.append((line, ov["reason"]))
                src = src.replace(line, f"; [docs-example override: skipped - {ov['reason']}]", 1)
                break
    with tempfile.TemporaryDirectory() as cwd:
        rc, out, err = _run_source(src, cwd)
    checks = overrides.get("must_contain", [])
    missing = [c for c in checks if c not in out]
    ok = rc == 0 and not missing
    print(f"in-a-nutshell: rc={rc}  must-contain: {len(checks) - len(missing)}/{len(checks)}"
          f"  skipped lines: {len(skipped)}")
    if skipped:
        for line, reason in skipped:
            print(f"    skipped: {line.strip()!r}\n             reason: {reason}")
    if err:
        print(f"    error: {err}")
    if missing:
        for m in missing:
            print(f"    MISSING output line: {m!r}")
    return ok


def _strip_prompt(block):
    """REPL-style transcripts in the reference are fenced with a leading
    `> ` on every line; strip it so the code is runnable."""
    lines = []
    for line in block.splitlines():
        if line.startswith("> "):
            lines.append(line[2:])
        elif line.strip() == ">":
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def run_language():
    """Run the reference fragments cumulatively, in page order, sharing one
    interpreter (which is how the page is meant to be read). Blocks the docs
    themselves mark as errors are ``expect_error``; blocks that are not
    runnable (missing context, unimplemented features, docs bugs) are
    overridden with an explicit reason."""
    overrides = _overrides("language.art")
    blocks = _blocks(os.path.join(DOCPAGES, "language.art"))
    block_overrides = overrides.get("blocks", {})
    expect_error = overrides.get("expect_error", {})

    from arturo import Interpreter

    interp = Interpreter()
    buf = io.StringIO()
    interp.context.out = buf
    results = []
    with tempfile.TemporaryDirectory() as cwd:
        prev_cwd = os.getcwd()
        os.chdir(cwd)
        try:
            for idx, raw in enumerate(blocks):
                block = _strip_prompt(raw) if overrides.get("prompt_strip") else raw
                ov = block_overrides.get(str(idx))
                if ov:
                    results.append((idx, "override", ov["reason"]))
                    continue
                try:
                    interp.exec(block)
                    status, err = "ok", ""
                except Exception as e:  # noqa: BLE001 - report anything
                    status, err = "error", f"{type(e).__name__}: {e}"
                expect = expect_error.get(str(idx))
                if expect is not None:
                    good = status == "error" and expect.lower() in err.lower()
                    results.append((idx, "expected-error-ok" if good else "FAILED",
                                    err or "ran clean (expected an error)"))
                elif status == "ok":
                    results.append((idx, "ok", ""))
                else:
                    results.append((idx, "FAILED", err))
        finally:
            os.chdir(prev_cwd)
    failed = [r for r in results if r[1] == "FAILED"]
    overridden = [r for r in results if r[1] == "override"]
    ok_count = sum(1 for r in results if r[1] in ("ok", "expected-error-ok"))
    print(f"language: {ok_count}/{len(blocks)} blocks pass "
          f"({len(overridden)} overridden, {len(failed)} failed)")
    for idx, _status, err in failed:
        print(f"    FAILED block {idx}: {err}")
    for idx, _status, reason in overridden:
        print(f"    override block {idx}: {reason}")
    return not failed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("gate", nargs="?", default="all",
                        choices=["all", "nutshell", "language"])
    args = parser.parse_args()
    ok = True
    if args.gate in ("all", "nutshell"):
        ok = run_nutshell() and ok
    if args.gate in ("all", "language"):
        ok = run_language() and ok
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
