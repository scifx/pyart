#!/usr/bin/env python3
"""ensure_parity - pin Arturo's `ensure` assertion contract.

`ensure` is the assertion primitive every official suite is written against,
so a drift here silently turns whole test files into no-ops. This gate records
the contract as executable cases and fails if pyart moves.

Two kinds of cases:

* CONTRACT  - behaviour upstream defines and pyart must match (both engines
              agree). A regression here is a bug in pyart.
* DIVERGENCE - cases where the reference binary is *wrong* (it hangs on a
              value-less block) or where the spec is silent. pyart's
              behaviour is recorded and asserted so it cannot drift either.

The `.that` attribute is upstream's real spelling (`Core.nim`, `checkAttr
("that")`); `.message` is not an attribute and must be ignored.

Why this file exists: the official suites cannot detect a broken `ensure`.
Of the 8380 `ensure` sites in `tests/unittests`, *every one* is written to
pass - not a single test expects an assertion to fail - so a mutant that
makes `ensure` accept everything keeps 67/80 passing and only breaks the
3 `tests/errors/assertion.*` goldens. This gate is the only thing that
fails when the per-value semantics drift.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, source, expected_exit, expected_stdout_marker, kind, note)
CASES = [
    # ---- the contract: only an explicit `false` fails -------------------
    ("false",          "ensure [false]",            1, None, "CONTRACT",
     "explicit false fails"),
    ("arrow-false",    "ensure -> false",           1, None, "CONTRACT",
     "-> form behaves the same"),
    ("compare-false",  "ensure [1 = 2]",            1, None, "CONTRACT",
     "a false comparison fails"),
    ("compare-true",   "ensure [1 = 1]",            0, "AFTER", "CONTRACT",
     "a true comparison passes"),
    ("true",           "ensure [true]",             0, "AFTER", "CONTRACT",
     "explicit true passes"),

    # ---- everything that is not `false` passes (upstream isFalse) -------
    ("null",           "ensure [null]",             0, "AFTER", "CONTRACT",
     "null is not false"),
    ("zero",           "ensure [0]",                0, "AFTER", "CONTRACT",
     "0 is not false (Arturo has no numeric truthiness)"),
    ("empty-string",   'ensure [""]',               0, "AFTER", "CONTRACT",
     "an empty string is not false"),

    # ---- `.that`: upstream's attribute for a custom failure message -----
    ("that-message",   'ensure.that: "custom" -> 1 = 2', 1, None, "CONTRACT",
     "`.that` attaches a message to the failure"),
    ("message-ignored", 'ensure.message: "custom" -> 1 = 2', 1, None, "CONTRACT",
     "`.message` is not an attribute and is ignored"),

    # ---- the divergence: value-less blocks ------------------------------
    # `execUnscoped` leaves no value on the stack for `print`/`do []`, and
    # upstream pops an empty stack -> the reference binary hangs and is
    # SIGKILLed (exit 137). pyart raises a clean Assertion Error instead.
    ("nothing-print",  'ensure [print "x"]',        1, None, "DIVERGENCE",
     "reference HANGS (137); pyart fails cleanly"),
    ("nothing-do",     "ensure [do []]",            1, None, "DIVERGENCE",
     "reference HANGS (137); pyart fails cleanly"),

    # ---- a trailing `store` leaves the stored value behind --------------
    # `ensure [x: 1]` passes in pyart (the store's value is 1, which is not
    # false); the reference hangs before it can decide.
    ("store-value",    "ensure [x: 1]",             0, "AFTER", "DIVERGENCE",
     "reference HANGS (137); pyart passes on the stored value"),

    # ---- the block runs UNSCOPED (`execUnscoped`) ----------------------
    # `do_block` (the old implementation) evaluated the condition in its own
    # scope, so a store inside it vanished. Upstream leaves it in the
    # caller's scope - verified identical in both engines.
    ("unscoped-store", "ensure [y: 5  true]\nprint [\"visible:\" y]",
     0, "visible: 5", "CONTRACT",
     "a store inside the condition lands in the caller's scope"),
    ("unscoped-update", "n: 0\nensure [n: n + 1  1 = 1]\nprint [\"n:\" n]",
     0, "n: 1", "CONTRACT",
     "the condition can update an existing binding"),

    # ---- statements with side effects still run ------------------------
    ("side-effect",    'ensure [print "side"  1 = 1]', 0, "side", "CONTRACT",
     "statements before the deciding one are not skipped"),

    # ---- a true condition may sit inside a function body ---------------
    # (the reference passes the two good cases and then hangs on the failing
    # one - see `failing-in-function`)
    ("passing-in-function",
     'f: $[x][\n    ensure [x > 0]\n    return x * 2\n]\nprint f 5',
     0, "10", "CONTRACT", "a passing ensure inside a function body"),

    # ---- the argument must be a block ----------------------------------
    # upstream declares `condition :block`; pyart's dispatcher does not yet
    # type-check builtin arguments (same gap as `while false [...]`), so a
    # bare expression is silently accepted. Recorded so the day the
    # dispatcher starts validating, this case flips deliberately.
    ("non-block-arg",  "ensure 1 = 1", 0, "AFTER", "DIVERGENCE",
     "reference raises a Type Error; pyart accepts any value (see KNOWN GAP)"),

    # ---- a failing ensure inside a function body -----------------------
    ("failing-in-function",
     'f: $[x][\n    ensure [x > 0]\n    return x * 2\n]\nprint f 5\nprint f -1',
     1, None, "DIVERGENCE", "reference HANGS (137); pyart raises cleanly"),
]


def run_pyart(source: str) -> tuple[int, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".art", delete=False,
                                     encoding="utf-8") as fh:
        fh.write(source + '\nprint "AFTER"\n')
        path = fh.name
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    try:
        proc = subprocess.run([sys.executable, "-m", "arturo", path],
                              cwd=tempfile.gettempdir(), env=env,
                              capture_output=True, text=True, timeout=30)
        return proc.returncode, proc.stdout
    finally:
        os.unlink(path)


def main() -> int:
    failures = []
    for name, source, want_code, marker, kind, note in CASES:
        code, out = run_pyart(source)
        code_ok = (code != 0) if want_code else (code == 0)
        marker_ok = True if marker is None else (marker in out)
        if not (code_ok and marker_ok):
            failures.append((name, kind, note, code, out.strip()))
        print(f"{'ok  ' if code_ok and marker_ok else 'FAIL'}  {kind:10} {name:16} "
              f"exit={code} {note}")
    total = len(CASES)
    if failures:
        print(f"\n{total - len(failures)}/{total} ensure contract cases passed")
        for name, kind, note, code, out in failures:
            print(f"  {name}: exit={code} out={out[:60]!r} ({note})")
        return 1
    print(f"\n{total}/{total} ensure contract cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
