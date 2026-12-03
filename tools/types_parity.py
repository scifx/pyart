#!/usr/bin/env python3
"""types_parity - pin user-type derivation (`define` / `is`) and the
error-box rendering of parse failures.

Upstream semantics being pinned (Types.nim):

* ``define :person [name surname]`` - a label-less block is a field list and
  generates a constructor, so ``to :person ["John" "Doe"]`` works.
* ``define :child is :parent [...]`` - the child inherits *every* field,
  method and default of the parent; the child's own definitions override
  what they redefine; the parent must stay untouched (an earlier pyart bug
  registered the merged spec under the parent's name and destroyed it).
* ``constructor [a :string]`` - a generated init that assigns ``this\\a: a``
  and asserts the declared type, so ``to :cat [15]`` fails with an
  Assertion error.
* A parse failure must be reported through the normal error box (a missing
  closing bracket used to escape as a Python traceback).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PARENT = '''
define :animal [
    init: constructor [nick :string age :integer]
    speak: method [] [
        print "..."
    ]
]
'''

# (name, source, expected exit, stdout must contain, stderr must contain)
CASES = [
    ("field-list-sugar",
     'define :person [name surname]\n'
     'p: to :person ["John" "Doe"]\nprint p',
     0, "[name:John surname:Doe]", ""),

    ("dictionary-construction",
     'define :person [name surname]\n'
     'p: to :person #[surname: "Doe", name: "John"]\nprint p',
     0, "[name:John surname:Doe]", ""),

    ("custom-init",
     'define :person [\n'
     '    init: method [name surname age][\n'
     '        this\\name: name\n'
     '        this\\surname: surname\n'
     '        this\\dob: now\\year - age\n'
     '    ]\n'
     ']\n'
     'jd: to :person ["John" "Doe" 38]\n'
     'print [jd\\name jd\\surname]',
     0, "John Doe", ""),

    # ---- derivation -----------------------------------------------------
    ("is-inherits-methods",
     PARENT + 'define :fish is :animal []\n'
     'bubble: to :fish ["Bubble" 1]\n'
     'do -> bubble\\speak',
     0, "...", ""),

    ("is-inherits-constructor",
     PARENT + 'define :fish is :animal []\n'
     'bubble: to :fish ["Bubble" 1]\n'
     'print bubble',
     0, "[nick:Bubble age:1]", ""),

    ("is-overrides-method",
     PARENT + 'define :cat is :animal [\n'
     '    speak: method [] [\n'
     '        print [~"|this\\nick|:" " \'meow!\'"]\n'
     '    ]\n'
     ']\n'
     'snowflake: to :cat ["Snowflake" 3]\n'
     'do -> snowflake\\speak',
     0, "Snowflake:", ""),

    ("is-parent-survives",
     PARENT + 'define :fish is :animal []\n'
     'scooby: to :animal ["Scooby" 7]\n'
     'do -> scooby\\speak\n'
     'print type scooby',
     0, ":animal", ""),

    ("is-inherits-fields",
     PARENT + 'define :fish is :animal []\n'
     'print get to :fish ["Bubble" 1] \'nick',
     0, "Bubble", ""),

    # a derived type that redefines `init` keeps the inherited methods
    ("is-override-init",
     '''
define :person [
    init: method [name, age][
        this\\name: capitalize name
        this\\age: age
    ]
    string: method [] [
        render "NAME: |this\\name|, AGE: |this\\age|"
    ]
    compare: method [that][
        if this\\age > that\\age -> return 1
        if this\\age = that\\age -> return 0
        if this\\age < that\\age -> return neg 1
    ]
]
define :student is :person [
    init: method [name, age, id][
        this\\name: capitalize name
        this\\age: age
        this\\id: id
    ]
    string: method [] [
        render "NAME: |this\\name|, AGE: |this\\age|, ID: |this\\id|"
    ]
]
a: to :person ["John" 16]
b: to :student ["Jane" 16 100]
print [compare a b]
print b
''',
     0, "0 \nNAME: Jane, AGE: 16, ID: 100", ""),

    # upstream's documented failure: too few arguments for the constructor
    ("init-arity-error",
     PARENT + 'define :cat is :animal [\n'
     '    speak: method [] [ print "meow" ]\n'
     ']\n'
     'a: to :cat []',
     1, None, "Not enough parameters"),

    ("undefined-parent",
     'define :fish is :nothing_here []', 1, None, "undefined type"),

    # ---- constructor type assertions ------------------------------------
    ("constructor-asserts-type",
     'define :cat [\n'
     '    init: constructor [nick :string]\n'
     '    meow: method [][ print this\\nick ]\n'
     ']\n'
     'snowflake: to :cat [15]',
     1, None, "Assertion"),

    ("constructor-ok",
     'define :cat [\n'
     '    init: constructor [nick :string]\n'
     '    meow: method [][ print this\\nick ]\n'
     ']\n'
     'snowflake: to :cat ["Snowflake"]\n'
     'do -> snowflake\\meow',
     0, "Snowflake", ""),

    # ---- parse errors are reported, not dumped --------------------------
    ("parse-error-box",
     'print "done"\nprint [\n    this\n    is\n    a\n    block',
     1, None, "Syntax Error"),

    ("parse-error-line",
     'print "done"\nprint [\n    this\n    is\n    a\n    block',
     1, None, "Line:"),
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
    for name, source, want_exit, want_out, want_err in CASES:
        code, out, err = run(source)
        ok = (code == 0) if want_exit == 0 else (code != 0)
        if ok and want_out is not None:
            ok = want_out in out
        if ok and want_err:
            ok = want_err.lower() in err.lower()
        if not ok:
            failures.append((name, code, out.strip()[:80], err.strip()[:120]))
        print(f"{'ok  ' if ok else 'FAIL'}  {name:26} exit={code}")
    total = len(CASES)
    if failures:
        print(f"\n{total - len(failures)}/{total} type cases passed")
        for name, code, out, err in failures:
            print(f"  {name}: exit={code} out={out!r} err={err!r}")
        return 1
    print(f"\n{total}/{total} type cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
