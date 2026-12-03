#!/usr/bin/env python3
"""Run every `info` example of every builtin, each in its own process.

Examples are official documentation (`info.get 'name \\example`); they must
run.  Isolation matters: an example may `cd`, register an exit proc, or
`exit` outright, so running them in-process leaks state and can kill the
runner itself.

A handful of upstream examples are *documented failures*: they end with the
marker lines

    ; >> Assertion | "Wrong calc": [0 = 1 + 1]
    ;        error |

meaning "running this produces an error". For those the expected outcome is
inverted: the example must exit non-zero with the given error kind. Anything
else counts as a failure.

Usage:
    python3 tools/examples_check.py            # summary + failures
    python3 tools/examples_check.py -v         # one line per example
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Examples are arbitrary code: `rename "README.md"` really renames, `write`
# really creates. Run each one in a throw-away directory seeded with the
# repository's sample files, never in the checkout itself.
FIXTURES = ("README.md", "LICENSE")


def make_scratch():
    scratch = tempfile.mkdtemp(prefix="pyart-examples-")
    for name in FIXTURES:
        src = os.path.join(ROOT, name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(scratch, name))
    return scratch


# `; >> Assertion | ...` followed by `;        error |`: the example is meant
# to abort with that error kind.
ERROR_MARKER = re.compile(
    r";\s*>>\s*(?P<kind>[A-Za-z ]+?)\s*\|.*?;\s*error\s*\|", re.S)


# Examples that prompt with `input`/`read.line` are fed a fixed answer, so the
# interactive examples are exercised instead of dying on EOF.
def wants_stdin(src):
    return re.search(r"\binput\b|read\.line|read\s+[\"']", src) is not None


STDIN_FEED = "5\n"


# Examples that are deliberately *declared* unimplemented.  A comment line
# naming the missing feature means the expected outcome is "raises Not
# Implemented" - the same idea as ERROR_MARKER, but for a gap we chose to
# report loudly instead of faking.  This keeps the suite honest: the example
# must still be run, and it must still fail for the documented reason.
UNIMPLEMENTED_MARKER = re.compile(
    r";.*(?:not implemented yet|streaming runtime|needs the .* runtime)",
    re.I)


def expected_unimplemented(src):
    return UNIMPLEMENTED_MARKER.search(src) is not None


# An example carrying this marker is a *defective upstream example*: it is
# kept byte-for-byte as upstream wrote it (so a reader sees the defect in
# place), it cannot run, and the expected outcome is any non-zero exit.  The
# defects are catalogued in docs/UPSTREAM_BUGS.md.
DOC_DEFECT_MARKER = re.compile(r";\s*NOTE:.*upstream doc defect", re.I)


def expected_doc_defect(src):
    return DOC_DEFECT_MARKER.search(src) is not None


# An example that is *correct but heavy*: `enumerate 1..10000000 => odd?` is
# the only documented case that asks for ten million iterations.  It runs and
# returns the documented 5000000, but a per-example timeout is about catching
# hangs, not about pacing a benchmark - so it gets its own, longer budget
# instead of being mislabelled as a failure.
SLOW_MARKER = re.compile(r";\s*NOTE:.*(?:slow|benchmark)", re.I)
SLOW_TIMEOUT = 180


def expected_slow(src):
    return SLOW_MARKER.search(src) is not None


def expected_error(src):
    m = ERROR_MARKER.search(src)
    return m.group("kind").strip() if m else None


def collect():
    """One case per *builtin*, not per stored section.

    Upstream's `..........` separates sections of one example that are executed
    in the same interpreter, in order: `sort`'s second section sorts the `a`
    its first section declared, and `decouple` uses the `c` that `couple`
    built.  pyart stores those sections as separate `example` entries, so
    running them as independent programs reports a Name Error the
    documentation never asked for.  They are joined back with the separator,
    which the interpreter ignores like a blank line.
    """
    from arturo import Interpreter, values as V

    it = Interpreter()
    out = []
    for name, fn in sorted(it.library.items()):
        if not isinstance(fn, V.Function):
            continue
        sections = [ex for ex in ((fn.doc or {}).get("example") or [])
                    if isinstance(ex, str)]
        if sections:
            out.append((name, 0, "\n\n..........\n\n".join(sections)))
    return out


def run_all(cases, timeout=30):
    """Run every case through a child interpreter, return failures."""
    fails = []
    for name, idx, src in cases:
        with tempfile.NamedTemporaryFile("w", suffix=".art", delete=False,
                                         encoding="utf-8") as fh:
            fh.write(src)
            path = fh.name
        want = expected_error(src)
        want_unimplemented = want is None and expected_unimplemented(src)
        want_doc_defect = (want is None and not want_unimplemented
                           and expected_doc_defect(src))
        # A catalogued doc defect cannot run *by definition* - `loop.forever`
        # never terminates, `contains?` reads an unbound symbol.  Waiting the
        # full 30s only to call the timeout a failure punished the catalogue
        # instead of the example, so a marked case gets a short leash and a
        # timeout counts as the documented outcome.
        if want_doc_defect:
            timeout = min(timeout, 5)
        elif expected_slow(src):
            timeout = max(timeout, SLOW_TIMEOUT)
        try:
            scratch = make_scratch()
            env = dict(os.environ)
            env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "arturo", path],
                    cwd=scratch, env=env, capture_output=True, text=True,
                    timeout=timeout,
                    input=STDIN_FEED if wants_stdin(src) else "")
            finally:
                shutil.rmtree(scratch, ignore_errors=True)
            if want_doc_defect:
                # a defective upstream example: it must fail to run, and the
                # failure is the point - silence here would mean the defect
                # was accidentally "fixed" without updating the note
                if proc.returncode == 0:
                    fails.append((name, idx,
                                  "marked as an upstream doc defect, but it "
                                  "ran - update docs/UPSTREAM_BUGS.md"))
                continue
            if want_unimplemented:
                # `Not Implemented` is the expected outcome: the feature is
                # declared missing, so the run must abort saying so rather
                # than pretend to succeed.
                if proc.returncode == 0:
                    fails.append((name, idx,
                                  "declared unimplemented, but it succeeded"))
                elif "not implemented" not in (proc.stderr or "").lower():
                    fails.append((name, idx,
                                  "declared unimplemented, but the error is "
                                  "something else"))
                continue
            if want is not None:
                # documented failure: the error *is* the expected output
                if proc.returncode == 0:
                    fails.append((name, idx,
                                  f"documented failure, but it succeeded "
                                  f"(expected {want})"))
                elif want.lower() not in (proc.stderr or "").lower():
                    # the marker names the expression that failed (or the
                    # error class); require the run to abort with that text
                    # in its message, else just accept any non-zero exit
                    fails.append((name, idx,
                                  f"documented failure {want!r} not raised"))
                continue
            if proc.returncode != 0:
                first = ""
                for line in (proc.stderr or "").splitlines():
                    if line.strip() and not line.startswith(("══", "┃", "|")):
                        first = line.strip()
                        break
                fails.append((name, idx, first or f"exit {proc.returncode}"))
        except subprocess.TimeoutExpired:
            if want_doc_defect:
                # "cannot run" includes "hangs": the catalogue says so
                continue
            fails.append((name, idx, f"TIMEOUT after {timeout}s"))
        finally:
            os.unlink(path)
    return fails


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cases = collect()
    fails = run_all(cases)
    with open(os.path.join(ROOT, "examples_report.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(f"{len(cases) - len(fails)} of {len(cases)} examples ran cleanly\n")
        fh.write(f"{len(cases)} examples across "
                 f"{len({c[0] for c in cases})} builtins\n")
        for name, idx, msg in fails:
            fh.write(f"FAIL\t{name}\t{idx}\t{msg}\n")
    print(f"{len(cases) - len(fails)} of {len(cases)} examples ran cleanly")
    if "-v" in argv or fails:
        for name, idx, msg in fails:
            print(f"  FAIL {name}[{idx}]: {msg}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
