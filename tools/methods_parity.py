#!/usr/bin/env python3
"""methods_parity - pin when a method actually runs.

Arturo has no implicit "call a zero-argument method just because you named
it" rule. `a\\speak` on its own *fetches* the method and throws the value
away; you have to say where it belongs:

  * `a: to :animal []!`  - the `!` separator (`opExec`) evaluates the rest of
                           the statement, so the call happens and its result
                           becomes the statement's value
  * `do -> a\\speak`      - same opcode, explicit
  * inside an expression - `print a\\name`, `x: a\\total` are ordinary calls
  * a type's own `get` magic method - the only case where fetching a
                           *missing* key runs user code

Upstream source: `src/vm/ast.nim` (`of exclamation: ... newCallNode(...,
opExec)`), `src/vm/exec.nim` (`of opExec: execUnscoped(doEval(...))`), and
`src/library/Collections.nim` (`of Object:` in `get`, which only consults
`x.magic.fetch(GetM)`).

A regression here is silent: the method simply never runs and the program
still exits 0.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ANIMAL = '''
define :animal [
    speak: method [] [
        print "speak!"
    ]
]
'''

# (name, source, expected stdout marker, expected absent marker, note)
CASES = [
    # ---- a bare statement does NOT run the method -----------------------
    ("bare-no-call", ANIMAL + 'a: to :animal []\na\\speak', None, "speak!",
     "bare `a\\speak` fetches, does not call"),

    # ---- the `!` separator evaluates the rest of the statement ----------
    ("bang-calls", ANIMAL + 'a: to :animal []!\na\\speak', "speak!", None,
     "`!` makes the following statement run"),

    ("bang-inline", ANIMAL + 'a: to :animal []!\na\\speak\nprint "after"',
     "after", None, "execution continues after `!`"),

    # ---- `do ->` is the explicit form -----------------------------------
    ("do-arrow-calls", ANIMAL + 'a: to :animal []\ndo -> a\\speak',
     "speak!", None, "`do ->` calls it"),

    ("do-block-calls", ANIMAL + 'a: to :animal []\ndo [a\\speak]',
     "speak!", None, "`do [...]` calls it"),

    # ---- inside an expression it is a normal call -----------------------
    ("in-print", ANIMAL + 'a: to :animal []!\nprint a\\speak', "speak!", None,
     "used as a value it runs"),

    ("in-loop", ANIMAL + 'a: to :animal []!\nloop 1..2 \'i [a\\speak]',
     "speak!", None, "runs once per iteration"),

    # ---- a method that takes arguments is a call in both forms ----------
    ("args-via-do",
     'define :cat [\n    init: constructor [age :integer]\n'
     '    grow: method [n :integer][\n        print ["grew" n]\n    ]\n]\n'
     'c: to :cat [3]\ndo -> c\\grow 5',
     "grew", None, "argument-taking method via do"),

    ("args-via-bang",
     'define :cat [\n    init: constructor [age :integer]\n'
     '    grow: method [n :integer][\n        print ["grew" n]\n    ]\n]\n'
     'c: to :cat [3]!\nc\\grow 5',
     "grew", None, "argument-taking method via `!`"),

    # ---- a method named like a builtin must still be *that* method ------
    ("shadows-builtin",
     'define :counter [\n    init: constructor [n :integer]\n'
     '    add: method [k :integer][\n        print ["custom add" k]\n    ]\n]\n'
     'c: to :counter [1]!\nc\\add 7',
     "custom add", None,
     "`add` resolves through the object, not the arithmetic builtin"),

    # ---- `get` magic method ---------------------------------------------
    ("magic-get",
     'define :person [\n    get: method [what][\n        "DEFAULT"\n    ]\n]\n'
     'p: to :person #[]\nprint p\\anything',
     "DEFAULT", None, "a type's `get` handles unknown keys"),

    ("no-magic-get-raises",
     'define :plain [name]\np: to :plain ["x"]\np\\nope',
     None, "DEFAULT", "without a `get` method a missing key still errors"),

    # ---- `write.json VALUE null` returns the JSON text, writes nothing ---
    # Upstream Files.nim, `write`:
    #     if y.kind==String: writeToFile(y.s, rez, append=(hadAttr("append")))
    #     else:              push(newString(rez))
    # so a `null` path is the documented way to *serialize* a value.  It is
    # easy to "fix" this into an error while tidying the write path, so pin
    # both the return kind and the exact text.
    ("write-json-null-returns-text",
     'r: write.json #[name: "John" age: 30] null\n'
     'print type r\n'
     'print r',
     '"name": "John"', None,
     "`write.json VALUE null` returns the JSON string"),

    ("write-json-null-is-string",
     'r: write.json #[a: 1] null\nprint type r',
     ":string", None, "the returned value is a :string, not a dictionary"),

    ("write-json-null-compact",
     'print write.json.compact #[a: 1 b: #[c: 2]] null',
     '{"a":1,"b":{"c":2}}', None, "`.compact` still applies on the null path"),

    ("write-json-null-writes-no-file",
     'discard write.json #[a: 1] null\nprint "ok"',
     "ok", None, "the null path must not create a file"),

    # ---- attributes are popped, not left for the next statement ---------
    # Upstream keeps attributes in one global table and every builtin reads
    # them with `hadAttr`/`checkAttr`, both of which *pop*.  A builtin that
    # declares an attribute but never pops it leaks it into whatever runs
    # next: `rename.directory` used to leave `.directory` behind, so the
    # following plain `write` created a directory instead of a file.
    ("attr-not-leaked-by-rename",
     'write.directory "" "d"\n'
     'rename.directory "d" "d2"\n'
     'write "hi" "f.txt"\n'
     'print ["dir?" directory? "f.txt" "file?" file? "f.txt"]',
     "dir? false", None,
     "rename.directory must consume .directory"),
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
    for name, source, want, forbid, note in CASES:
        code, out, err = run(source)
        ok = True
        if want is not None and want not in out:
            ok = False
        if forbid is not None and forbid in out:
            ok = False
        if not ok:
            failures.append((name, code, out.strip()[:70], err.strip()[:90], note))
        print(f"{'ok  ' if ok else 'FAIL'}  {name:20} {note}")
    total = len(CASES)
    if failures:
        print(f"\n{total - len(failures)}/{total} method cases passed")
        for name, code, out, err, note in failures:
            print(f"  {name}: exit={code} out={out!r} err={err!r}")
        return 1
    print(f"\n{total}/{total} method cases passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
