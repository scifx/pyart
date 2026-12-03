#!/usr/bin/env python3
"""datearith_parity - pin `date + quantity`, `date - quantity`, `date - date`.

Upstream arturo-lang/arturo has no date arithmetic: `+`/`-` reject any date
operand with a Type Error, even though `add`/`sub` document exactly those
expressions.  The scifx/Arturo-Future fork implements them, and these cases
are transcribed from its `tests/unittests/lib.dates.art` (topics "date
arithmetic" and "date shifting") so the port matches the fork, not the
broken upstream behaviour.

The fork's own syntax (`topic « ...`, `passed`) is not part of the language
here, so each assertion is expressed as a plain `ensure` - the same check,
without the test-framework wrapper.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, arturo source, note) - every case must exit 0
CASES = [
    ("sub-two-dates",
     'd1: to :date "1995-02-03T12:00:00+08:00"\n'
     'd2: to :date "2025-06-09T12:00:00+08:00"\n'
     'delta: d2 - d1\n'
     'ensure -> quantity? delta\n'
     'ensure -> 957657600 = scalar delta --> `s',
     "date - date gives elapsed time as a time quantity"),

    ("convert-delta-units",
     'd1: to :date "1995-02-03T12:00:00+08:00"\n'
     'd2: to :date "2025-06-09T12:00:00+08:00"\n'
     'delta: d2 - d1\n'
     'ensure -> 15960960 = scalar delta --> `min\n'
     'ensure -> 266016   = scalar delta --> `h\n'
     'ensure -> 11084    = scalar delta --> `day',
     "the difference converts to any unit"),

    ("difference-respects-offsets",
     'ensure -> 0 = scalar ((to :date "2021-03-22T12:25:30+01:00") -\n'
     '                      (to :date "2021-03-22T11:25:30+00:00")) --> `s\n'
     'ensure -> 3600 = scalar ((to :date "2021-03-22T11:25:30+00:00") -\n'
     '                         (to :date "2021-03-22T11:25:30+01:00")) --> `s',
     "same instant is zero; same wall clock in two zones is one hour"),

    ("negative-difference",
     'd1: to :date "1995-02-03T12:00:00+08:00"\n'
     'd2: to :date "2025-06-09T12:00:00+08:00"\n'
     'ensure -> negative? scalar (d1 - d2) --> `s',
     "the difference can be negative"),

    ("shift-basic",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> date? base + 3`days\n'
     'ensure -> (to :date "2021-03-25T11:25:30+00:00") = base + 3`days\n'
     'ensure -> (to :date "2021-03-19T11:25:30+00:00") = base - 3`days',
     "quantity shifts a date forwards and backwards"),

    ("shift-commutative",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> (base + 3`days) = (3`days + base)',
     "`date + quantity` == `quantity + date`"),

    ("shift-unit-conversion",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> (base + 1`day)  = base + 24`h\n'
     'ensure -> (base + 1`h)    = base + 60`min\n'
     'ensure -> (base + 1`min)  = base + 60`s\n'
     'ensure -> (base + 2`wk)   = base + 14`days',
     "duration units convert as needed"),

    ("shift-calendar-months-years",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> (to :date "2021-04-22T11:25:30+00:00") = base + 1`mo\n'
     'ensure -> (to :date "2022-03-22T11:25:30+00:00") = base + 1`yr\n'
     'ensure -> (after.months:1 base) = base + 1`mo\n'
     'ensure -> (after.years:1 base)  = base + 1`yr',
     "months/years shift the calendar and agree with after.*"),

    ("shift-subsecond",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> 1500 = scalar ((base + 1500`ms) - base) --> `ms\n'
     'ensure -> 1    = scalar ((base + 1000`ns) - base) --> `us',
     "sub-second precision survives the round-trip (microseconds)"),

    ("shift-roundtrip",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> base = (base + 3`days) - 3`days',
     "adding then subtracting the same interval is identity"),

    ("roundtrip-original-issue",
     'd1: to :date "1995-02-03T12:00:00+08:00"\n'
     'd2: to :date "2025-06-09T12:00:00+08:00"\n'
     'ensure -> d2 = d1 + (d2 - d1)',
     "d1 + (d2 - d1) == d2"),

    # The date *dictionary* is part of the type's surface: `get`, `d\\name`
    # and `d\\name`-style paths all read the table `newDate`
    # (values/value.nim) builds.  A re-audit found pyart inventing a twelfth
    # `timestamp` key (inherited from scifx/Arturo-Future, absent upstream)
    # and missing `Day`, `Month`, `nanosecond` and a sane `utc`.
    ("date-keys-upstream-set",
     'd: to :date "2020-10-23T14:16:13+02:00"\n'
     'ensure -> 14 = d\\hour\n'
     'ensure -> 16 = d\\minute\n'
     'ensure -> 13 = d\\second\n'
     'ensure -> 23 = d\\day\n'
     'ensure -> 10 = d\\month\n'
     'ensure -> 2020 = d\\year\n'
     'ensure -> 7200 = d\\utc\n'
     'ensure -> 0 = d\\nanosecond',
     "the numeric date keys, `utc` as the signed offset"),

    ("date-string-keys",
     'd: to :date "2020-10-23T14:16:13+02:00"\n'
     'ensure -> "Friday" = d\\Day\n'
     'ensure -> "October" = d\\Month\n'
     'ensure -> 296 = d\\days',
     "`Day`/`Month` are capitalised keys; `days` is Nim's 0-based yearday"),

    ("date-has-no-timestamp-key",
     'd: to :date "2020-10-23T14:16:13+02:00"\n'
     'ensure -> error? try [ d\\timestamp ]\n'
     'ensure -> error? try [ get d "timestamp" ]',
     "upstream has no `timestamp` component (fork-only extension)"),

    ("reject-non-duration",
     'base: to :date "2021-03-22T11:25:30+00:00"\n'
     'ensure -> error? try [ base + 3`m ]',
     "only a duration may shift a date"),
]


def run(source: str):
    with tempfile.NamedTemporaryFile("w", suffix=".art", delete=False,
                                     encoding="utf-8") as fh:
        fh.write(source)
        path = fh.name
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    try:
        proc = subprocess.run([sys.executable, "-m", "arturo", path],
                              cwd=tempfile.gettempdir(), env=env,
                              capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout, proc.stderr
    finally:
        os.unlink(path)


def main() -> int:
    failures = []
    for name, source, note in CASES:
        code, out, err = run(source)
        ok = code == 0
        if not ok:
            first = ""
            for line in (err or "").splitlines():
                if line.strip() and not line.startswith(("══", "┃", "|")):
                    first = line.strip()
                    break
            failures.append((name, first))
        print(f"{'ok  ' if ok else 'FAIL'}  {name:28} {note}")
    total = len(CASES)
    if failures:
        print(f"\n{total - len(failures)}/{total} date arithmetic cases passed")
        for name, msg in failures:
            print(f"  {name}: {msg}")
        return 1
    print(f"\n{total}/{total} date arithmetic cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
