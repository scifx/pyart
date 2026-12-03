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


def expected_error(src):
    m = ERROR_MARKER.search(src)
    return m.group("kind").strip() if m else None


def collect():
    from arturo import Interpreter, values as V

    it = Interpreter()
    out = []
    for name, fn in sorted(it.library.items()):
        if not isinstance(fn, V.Function):
            continue
        for idx, ex in enumerate((fn.doc or {}).get("example") or []):
            if isinstance(ex, str):
                out.append((name, idx, ex))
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
