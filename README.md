# Pyart — Arturo in Python

[![python](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#2-quick-start)
[![tests](https://img.shields.io/badge/tests-141%2F141-brightgreen.svg)](#1-status-at-a-glance)
[![examples](https://img.shields.io/badge/examples-338%2F338-brightgreen.svg)](#4-benchmarks)
[![changelog](https://img.shields.io/badge/changelog-docs%2FCHANGELOG.md-lightgrey.svg)](docs/CHANGELOG.md)

A from-scratch Python implementation of the [Arturo](https://arturo-lang.io) programming
language: tokenizer, parser, arity-driven AST builder, tree-walking evaluator, value
system and a large part of the standard library.

The port is developed **against the reference implementation**
([`arturo-lang/arturo`](https://github.com/arturo-lang/arturo), written in Nim,
`0.10.1-dev`) and is validated by running the real Arturo example corpus and comparing
the output byte for byte.

```console
$ python3 -m arturo -e 'print "Hello world!"'
Hello world!
```

**Contents** · [1. Status at a glance](#1-status-at-a-glance) · [2. Quick start](#2-quick-start) ·
[3. Project layout](#3-project-layout) · [4. Benchmarks](#4-benchmarks) ·
[5. Standard library coverage](#5-standard-library-coverage) ·
[6. Extending the library](#6-extending-the-library) ·
[7. Development workflow](#7-development-workflow) ·
[8. Known deviations from the reference implementation](#8-known-deviations-from-the-reference-implementation) ·
[9. Roadmap](#9-roadmap)

---

## 1. Status at a glance

| | |
| --- | --- |
| Example benchmark | **338 / 338 (100 %)** of the examples the reference runtime passes (`--jobs 4 --timeout 60`, re-verified 2026-12-02) |
| Language tests | **141 / 141** (`tests/test_language.py`) |
| Doc pages (official) | in-a-nutshell: **rc=0, 16/16** must-contain; language reference: **87/96 blocks run, 9 overridden with reasons, 0 failed** — and **byte-identical stdout** to the reference binary (see below) |
| Reference smoke tests | `smoke.art` output **byte-identical** to the expected output; `verify-rules.art` **39 / 39** |
| Doc-example census | **668 / 775** byte-identical with the reference binary (`tools/cross_check.py --from-docs`, re-run 2026-12-01 after stage 10; the case universe is 777 cases because doc examples were moved inline with `@pymeta`, replacing the 802-case docs JSON) |
| Builtin library | **427 implemented** of 536 declared names (109 still stubs, see [`docs/BUILTIN_STATUS.md`](docs/BUILTIN_STATUS.md)) |
| Code size | ~22.5k lines of Python |
| Main remaining blocker | interpreter **speed** (a few compute-heavy examples need 20–50 s) |

### Current progress (2026-12-02)

Current work compares every upstream library module at Arturo revision
`4e549e105c54af2e250381d578474b9064d9d4d2`; all modules except `Ui.nim` are in scope.
The audit lists 395 non-UI builtin declarations and 398 source example blocks, with a
module-by-module dependency order in [`docs/ARTURO_PORT_PLAN.md`](docs/ARTURO_PORT_PLAN.md).
The local suite is **141/141**, and the latest full reference-pass benchmark is **338/338**
with a 60-second timeout (`--jobs 4 --timeout 60`). The registry reports **427 implemented / 109 stubs**; current
completed work and explicit acceptance gaps are tracked in [`docs/PROGRESS.md`](docs/PROGRESS.md);
each landed stage is summarised in [`docs/CHANGELOG.md`](docs/CHANGELOG.md).

**2026-12-02** implemented the missing iterator builtins end to end — `arrange` (stable sort by the action's key, `.descending`, `.with`), `collect`/`collect.after` (while-truthy collection), `maximum`/`minimum` (key comparison, `.value`, `null` on empty) — fixed a `set`-store value leaking into `@[ ... ]` collectors, and fixed a leak of declared-but-unimplemented attributes into later calls. See [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for the full entry, including the upstream iterator-suite re-run (76 → 54 failures, all accounted for; the remaining ones are deferred iterator-sync work or master-only semantics).

**Stage 3 (2026-12-01)** makes the two official documentation pages passable and
differential-checks everything against the reference binary (`scifx/arturo-language-skill`,
bundled `arturo 0.10.1-dev+43`): the in-a-nutshell page runs and its output is
**byte-identical** to the reference binary; the language-reference page runs
**87/96 fragments cumulatively** with the other 9 recorded as overridden (documentation
bugs, page-order artifacts or not-yet-ported features) — again byte-identical stdout on
the runnable content; `tools/doc_examples.py` is the gate. The 802-example census improved
to **589 identical** (from 551) after fixing iterator-parameter shadowing, `sort.by:` on
objects, char ranges (`'a'..'c'`), `type`/`is?` on objects and `log 0.0 → -∞`. Four
remaining blocks (86/87/91/92) are executed by the port but **hang the reference binary
itself**, verified line by line.

**Stage 10 (2026-12-01)** fixed the frame-undo (scope rollback) semantics to match the
upstream **source** at `f956424df4`:

- **`unset`** inside a function now records the slot in the innermost non-inline frame on
  first touch and then pops the symbol — mirroring upstream `UnsetSym`
  (`recordScopeWrite` + `Syms.del`). Function frames roll back unsets.
- **`with` closures** pre-store their captured words in the *ambient* scope at evaluation
  time (no private captured frame). The captured values are frozen at `with`-call time
  (upstream calls `FetchSym` at creation and embeds them as constants), exactly as the
  port does. Block output collectors skip store/`let` statements, matching the VM stack
  (upstream's store opcode pushes nothing) — `print some-with-closure` no longer leaks
  the assigned value into the output.
- **`using`** was audited against the upstream source and the reference binary
  (injection, nesting, leakless restore); it was already correct and is unchanged.
- Differential probes and the full gate suite were re-run (`test_language.py` 111/111,
  `doc_examples.py language` 87/96, benchmarks **338/338**); `docs/PROGRESS.md` carries
  the full probe matrix.

**Stage 1 (2026-11-30)** split the catch-all `arturo/builtins/misc.py` into per-module files
mirroring the official `src/library/*.nim` layout (`files.py`, `paths.py`, `system.py`,
`crypto.py`, `reflection.py`, `dates.py`, `core.py` for `module`/`import`/`export`).

**Accepted divergence vs the bundled binary** (see below): `with` closures created at top
level and evaluated inside a function leak their stores past the function exit in the
bundled `arturo 0.10.1-dev+43` build; the port implements the source semantics and rolls
back correctly.

`info.get` uses a checked-in source snapshot from the pinned Arturo revision. Reflection
and function metadata are partial, not a claim that the whole Reflection module is done.
Async process/task behavior and most source examples remain to be ported and
differentially verified.

---

## 2. Quick start

No packaging step is required — run from the repository root (Python 3.9+).

```console
$ python3 -m arturo path/to/script.art      # run a file
$ python3 -m arturo -e 'print 2 * 3 + 4'    # evaluate a snippet  -> 14
$ python3 -m arturo                         # interactive REPL
```

Embedding it:

```python
from arturo import Interpreter

interp = Interpreter()
interp.exec('x: [1 2 3]')
print(interp.exec('size x').data)    # 3   (exec returns the last value)
print(interp.get('x'))               # <Block [1 2 3]>  (a variable)
interp.exec_file('script.art')
```

`Interpreter(out=..., argv=[...])` lets you capture output and set the program
arguments (`args`, `script`).

### Interactive console

Running `python3 -m arturo` with no arguments starts the port of the official console
(`src/scripts/console.art`). Results auto-print after every entry:

```console
❯ 1 + 2
→ 3 :integer                                                            0.20 ms
❯ x: [1 2 3]
→ [1 2 3] :block                                                        0.25 ms
❯
```

Features (mirroring `console.art`, pinned revision above):

* **Auto-print** of the value left behind by each entry — no manual `print` needed —
  with `:type` suffix, gray output and right-aligned per-entry timing (`ms`/`s`).
* **Settings object** bound as `Repl` (a dictionary). Changes apply immediately and
  **persist** to `~/.arturo/config.json`; unknown/invalid values are ignored.

  | setting | default | meaning |
  | --- | --- | --- |
  | `intro?` `clearScreen?` `completions?` `hints?` `results?` `timings?` `types?` | `true` | UI/behaviour toggles |
  | `inspect?` `cleanStack?` | `false` | `inspect`-style result view / clear value stack |
  | `promptColor` | `#orange` | prompt color (RGB) |

  Example: `Repl\timings?: false` — takes effect immediately and is remembered.

* **Startup file**: `~/.arturo/repl.art` runs before the first prompt (session values
  only, like upstream; not persisted). **History**: `~/.arturo/history.lst`
  (last 2000 lines).
* **Multi-line input**: open a bracket or leave a string unterminated and the console
  continues with a `.. ` prompt; closing it evaluates the entry.
* **TAB completion** for all builtins (plus `name.attr ` attribute completions and user
  symbols). Completing against several matches shows the candidate list with one-line
  docs, like upstream's hints.
* **`help`** lists every implemented builtin (name, signature, one-line description);
  **`lookup "read"`** searches names, descriptions and parameter/return types
  (e.g. `lookup :integer`).
* **Readline**: line editing, `UP` history, `Ctrl+R` search; `NO_COLOR=1` or
  `TERM=dumb` disables colors.
* Non-tty stdin (pipes) is supported for scripted probes:

  ```console
  $ printf '1 + 2\nexit\n' | python3 -m arturo
  ```

---

## 3. Project layout

| Python module | Ported from | Contents |
| --- | --- | --- |
| `arturo/parser.py` | `src/vm/parse.nim` | tokenizer + block parser: symbols, literals, labels, attributes, paths, strings (`"…"`, `«…`, `««…»»`, `{…}`, `{:…:}`, `{/regex/}`, `---…---`, `~"…|code|…"`), numbers, comments |
| `arturo/ast.py` | `src/vm/ast.nim` | arity-driven AST generation: prefix/infix calls, attribute stacking, `->`, `=>`, `::`, `!`, paths, pipes; also the **compiled fast paths** (`Node.fast`) |
| `arturo/evaluator.py` | `src/vm/eval.nim`, `exec.nim` | tree-walking evaluator, scopes/frames, attribute stack, signals (`break`/`continue`/`return`/`ensure`), collectors, error values |
| `arturo/values.py` | `src/vm/values/*` | value hierarchy (integer, floating, rational, complex, logical, quantity, char, string, block, inline, dictionary, object, range, date, binary, function, iterator, …), printing/formatting, comparison |
| `arturo/library.py` | `src/vm/lib.nim` | symbol table shared by parser, AST builder and evaluator |
| `arturo/reflection.py` | `helpers/helper.nim`, `src/library/*.nim` | inline-declared `info` metadata, examples, and user-function data comments |
| `arturo/signatures.py` | `src/library/*.nim` | **536** declared names + accepted attributes (drives parsing of every call) |
| `arturo/builtins/*.py` | `src/library/*.nim` | the standard library: `core`, `collections`, `strings`, `iterators`, `numbers`, `dates`, `files`, `paths`, `system`, `crypto`, `reflection` (+ `_paths.py` helpers) |
| `arturo/nimtime.py` | `std/times` | date pattern handling (`yyyy-MM-dd`, `dddd`, …) |
| `arturo/cli.py` | `src/arturo.nim` | command line entry point |
| `arturo/repl.py` | `src/arturo.nim`, `src/scripts/console.art` | interactive console: auto-print, hints, completion, persistent settings |
| `tools/inventory.py` | — | regenerates the implemented/stub inventory in `docs/` |
| `tools/audit_upstream_library.py` | `src/library/*.nim` | compares source builtin declarations and reports per-module implementation names |
| `tests/test_language.py` | — | 141 language-level checks |
| `benchmarks/` | — | harness that runs the upstream examples and diffs their output |

### Core language semantics covered by the current regression corpus

* **Right-to-left evaluation, no operator precedence** — `2 * 3 + 4` is `14`,
  `(2 * 3) + 4` is `10`.
* **Arity-driven calls** — a word that names a function consumes exactly as many values
  as the function takes, which is why `print 1 + 2` needs no parentheses.
* **Blocks are lazy**; `@[…]` (`array`) and `do` evaluate them.
* **Attributes** (`.descending`, `.with: ","`) live on a stack that builtins pop;
  `.attr` / `.attr?` / `.attrs` behave differently.
* **Scoping** — blocks have no scope, functions isolate (with `.inline` running in the
  caller's scope), iterators restore the variables they inject.
* **Values are references** — `a: [1 2]; b: a; 'b ++ 3` makes `a` grow too; `new`
  copies. String literals are detached on assignment so the same rules hold for them.
* **In-place updates via literals** — `'xs ++ 4`, `inc 'i`, `sort 'xs`, `d\key: v`.
* **`=>` injects implicit parameters** (`&`, `__`) into a block; `->` wraps the next
  statement as a single-value block.
* `do.times: n [block]` executes a block n times; `do` without `.times` executes once.
* `if`/`if?`/`else`, `when`/`when?`, `switch`/`switch?`, `case`, `unless`/`unless?`,
  `while`, `until`, `try`/`throw`/`panic`/`ensure`, `loop`/`map`/`select`/`filter`/
  `fold`/`collect`/`arrange`, `return`/`break`/`continue`.

---

## 4. Benchmarks

`benchmarks/examples/` contains the upstream Arturo examples (668 `.art` files, 488 of
them with an expected `.res` file). Only the examples that the **reference runtime
itself passes** are scored — 338 files, listed in `benchmarks/reference_pass.json`.

```console
$ python3 benchmarks/run_examples.py --jobs 2 --timeout 60   # full run (~40 min on 2 CPUs)
$ python3 benchmarks/run_examples.py --jobs 8 --timeout 60   # faster on a bigger box
$ python3 benchmarks/one.py "100 doors"                      # debug one example
$ python3 benchmarks/run_examples.py --show-fail 30          # + worst offenders
```

Latest full run after the current implementation (`--jobs 4 --timeout 60`,
re-verified 2026-12-02):

```
passed 338/338 examples (100%)
plus 39 examples the reference runtime itself cannot run
```

All reference-passing examples completed within the 60-second limit. The slowest were:

| example | time |
| --- | ---: |
| `perfect numbers` | 32.8 s |
| `curzon numbers` | 27.5 s |
| `permutations - derangements` | 20.7 s |
| `changeable words` | 18.4 s |
| `abundant odd numbers` | 11.5 s |
| `truncatable primes` | 10.1 s |
| `circular primes` | 6.8 s |
| `ascending primes` | 6.1 s |

The default harness timeout is 20 seconds, so use `--timeout 60` for the full reference
set on a constrained machine.

---

## 5. Standard library coverage

`arturo/signatures.py` knows every name the reference library declares (536 of them), so
parsing and arity handling are complete even for builtins that are not implemented yet.
An unimplemented builtin raises `Not Implemented`, which makes the gaps obvious instead
of silently producing wrong results. Layout mirrors the upstream `src/library/*.nim`
files one-to-one; modules not implemented yet exist as empty, documented files so the
mapping never drifts.

| Python module | # |
| --- | ---: |
| `quantities.py` — quantity types, predicates, conversions, unit tables | 71 |
| `numbers.py` — math, trigonometric functions, primes, random | 67 |
| `collections.py` — blocks, dictionaries, ranges, sorting, `split` | 46 |
| `types.py` — `to`, `type`, `define`, type predicates, user types | 41 |
| `core.py` — control flow, `define` helpers, `express`, `import`… | 31 |
| `strings.py` — padding, formatting, regex, encoding | 27 |
| `dates.py` — `now`, `today`, date arithmetic and predicates | 14 |
| `iterators.py` — `loop`/`map`/`select`/`filter`/`fold`/… | 15 |
| `files.py` — `read`, `write`, `copy`, `move`, `delete`, `zip` | 15 |
| `system.py` — `execute`, `args`, `sys`, `process`, `env`, `panic` | 13 |
| `paths.py` — `absolute`, `absolute?`, `relative`, `list`, `extract` | 6 |
| `statistics.py` — `average`, `median`, `variance`, `deviation`, `skewness`, `kurtosis` | 6 |
| `crypto.py` — `digest`, `crc`, `encode`, `decode` | 5 |
| `exceptions.py` — `throw`, `try`, `throws?` | 3 |
| `io.py` — `print`, `prints`, `input`, `clear`, `color` | 5 |
| `reflection.py` — `info`, `arity`, `inspect`, `attrs`, `stack`, `benchmark` | 11 |
| `arithmetic.py` — `add`, `sub`, `mul`, `div`, `fdiv`, `mod`, `pow`, `inc`, `dec`, `neg`, `divmod` | 11 |
| `logic.py` — boolean combinators and `any?`/`all?` | 11 |
| `comparison.py` — `compare`, `equal?`, `less?`, `greater?`, `between?`, … | 9 |
| `bitwise.py` — `and`, `or`, `xor`, `nand`, `nor`, `xnor`, `shl`, `shr`, `not` | 9 |
| `sets.py` — `union`, `intersection`, `difference`, `powerset`, `subset?`, … | 8 |
| `net.py` — `request` | 1 |
| `colors.py` / `databases.py` / `events.py` / `sockets.py` / `streams.py` / `tasks.py` — placeholders (`request` is the only network builtin so far) | 0 |
| *(registered but currently stubbed)* | 109 |

**Full list**: [`docs/BUILTIN_STATUS.md`](docs/BUILTIN_STATUS.md) (regenerate with
`python3 tools/inventory.py --markdown > docs/BUILTIN_STATUS.md`).

### Remaining library gaps (109 registered stubs)

The broader signature registry includes generated predicates and translated aliases in
addition to the 395 static non-UI source declarations. Use [`docs/BUILTIN_STATUS.md`](docs/BUILTIN_STATUS.md)
for the exact current stub list and [`docs/ARTURO_PORT_PLAN.md`](docs/ARTURO_PORT_PLAN.md)
for upstream module/function coverage. Important unfinished areas include unit-family
predicates and aliases, colors, quantity introspection, filesystem/terminal operations,
configuration and asynchronous process handling, networking, databases, streams, tasks,
events and the remaining type/core helpers. `Ui.nim` is the only module intentionally
excluded from the target scope.

---

## 6. Extending the library (Python -> Arturo words)

The recommended way to expose a Python function as an Arturo word is the
``@pyword`` decorator. Type annotations drive both the argument conversion and
the reflection metadata, so the word you add is fully inspectable from Arturo
(``info.get``, ``arity``, ``symbols``) with zero extra bookkeeping:

```python
from arturo import Interpreter, pyword

@pyword
def slugify(text: str) -> str:
    """convert TEXT to a url-safe slug"""
    import re
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")

interp = Interpreter()          # picks up every pending @pyword
interp.exec('print slugify "Hello, World!"')   # -> hello-world
interp.exec("print info.get 'slugify")          # name/type/args/returns/...
```

Rules (all checked at decoration time, with explanatory errors):

* positional parameters become Arturo's positional arguments — their number is
  the word's arity, no hand-written ``arity=`` to get wrong;
* keyword-only parameters become Arturo *attributes* and must have defaults:
  ``repeat(text: str, *, times: int = 2, shout: bool = False)`` gives you
  ``repeat.times:3 "ha"`` (valued attribute) and ``repeat.shout "ha"``
  (presence flag);
* annotations map Python types to Arturo types both ways
  (``str/int/float/bool/list/dict/bytes`` ... ; unannotated parameters receive
  the raw ``Value``; return ``None`` to push nothing, ``Optional[...]`` to push
  Arturo's ``null``);
* the first parameter may be annotated ``ev: "Evaluator"`` to get raw evaluator
  access instead of an argument — this is the escape hatch used for library
  internals that need ``ev.do_block`` / the attribute stack;
* word names are validated by round-tripping through the real lexer, so
  ``-``/``.`` never silently tokenise as operators.

```python
from arturo import pyword, pymeta

@pyword                                # simple case, annotated
def tailLog(path: str, *, lines: int = 10) -> str:
    """last LINES of PATH"""
    ...

@pymeta(args={"path": ":string"}, returns=":any",   # raw (ev, args) impl
        doc="read JSON from a file path")           # (e.g. needs the evaluator,
@builtin("read.json", arity=1)                      # factories, control flow)
def _read_json(ev, args): ...
```

* ``@pymeta`` attaches the same reflection metadata to a raw ``(ev, args)``
  builtin without changing its call path — this is how every factory-generated
  word (trig table, unit predicates) and every dotted extension
  (``read.json``) now reports honest argument/return/attribute info.
* ``Interpreter.register_python(fn)`` registers a word at runtime (optionally
  ``name=``), bumping the library version so cached compile trees invalidate;
  ``interp.install_pyword(word=fn, ...)`` is a convenience spelling.
* Conversions live in ``arturo/marshal.py`` (``to_value`` / ``from_value``)
  and are public API for embedders.
* Lower level: ``@builtin(name, arity, attrs=[...])`` declares a new builtin
  and its arity (the parser consults this table); ``@impl(name)`` attaches or
  replaces the Python body of a builtin that ``signatures.py`` already
  declares; handlers are ``fn(ev, args) -> Value``.
* Anything declared in ``signatures.py`` without an implementation is installed
  as a "Not Implemented" stub, so the library can be filled in incrementally.

See [`docs/EXTENDING.md`](docs/EXTENDING.md) for the full contract,
[`docs/PITFALLS.md`](docs/PITFALLS.md) for the currently known traps and
[`docs/PENDING_FIXES.md`](docs/PENDING_FIXES.md) for the tracked list of
pending fixes.

---

## 7. Development workflow

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the full development contract (ground rules,
gate commands, working against the reference binary, commit and changelog conventions).
The short version:

```console
$ python3 tests/test_language.py              # 141 language checks (fast)
$ python3 tools/doc_examples.py all           # both official doc pages (nutshell + language reference)
$ python3 benchmarks/one.py "bead sort"       # run one example + diff with the .res
$ python3 tools/inventory.py                  # builtin coverage report
```

If you have the reference binary (e.g. from `scifx/arturo-language-skill`), the strongest
single check is the byte-identical comparison — this is how the doc pages and the census
are gated:

```console
$ python3 -m arturo /tmp/arturo-skill/tests/smoke.art   > out.txt && diff out.txt /tmp/arturo-skill/tests/expected-smoke.txt
$ python3 -m arturo /tmp/arturo-skill/tests/verify-rules.art    # 39/39
```

When behaviour is unclear, the reference binary is the source of truth:

```console
$ arturo --no-color probe.art                 # reference implementation
$ python3 -m arturo probe.art                 # the port
```

A good habit while porting: write the snippet to a file (the reference implementation
parses `-e` differently), run both, and diff.

### Performance notes

The interpreter evaluates the AST with compiled closures: `ast._compile_node` attaches a
`Node.fast` callable to constants, variables, simple calls and single-child stores, and
specialises integer arithmetic/comparison (`_INT_SPEC`) so that tight loops such as
`select 1..n 'i -> 0 = n % i` avoid the generic dispatch path. Frozen literals are thawed
on *store* (not on every evaluation). Typical cost is ~1.5–2 µs per interpreted loop
iteration, 20–50× slower than the compiled Nim runtime — which is exactly why the
handful of heavy examples above are borderline.

---

## 8. Known deviations from the reference implementation

The current measurement is `tools/cross_check.py --from-docs` (official documentation
examples through both the port and the reference binary):
**668 identical · both-error 40 · 31 missing in the port · 8 genuine mismatches ·
11 accepted by the port but rejected by the reference · 14 timeouts of the reference
itself · 1 port timeout · 2 both-timeout** (775 run of 777 enumerated; 2 sources skipped
by the `benchmark` filter; the case universe shrank when doc examples moved inline).
The 8 mismatches are the known class plus one metadata-field divergence:
`gamma`/`skewness` (1 ulp), `symbols` (extension superset), `sys`/`process` (identity),
`shuffle#1` (RNG), `set#2` (the port keeps the documented behaviour),
and `info#2` (the reference embeds `line:`/`source:` Nim declaration-site fields, which the
port deliberately omits — they point at the upstream Nim sources).
`tools/difftest.py` (a smaller hand-built corpus) found the earlier deviations:

| area | deviation |
| --- | --- |
| `->` arrow bodies | only the *next statement* is captured — the parser has no newline/indentation information, so a multi-line chain after `->` is grouped differently than in Arturo |
| date arithmetic | `date - date` raises `Type Error: cannot subtract date from date`; the reference returns a `:duration` |
| `truncate` | the reference keeps the string unchanged in a few cutoff/filler edge cases where the port truncates |
| `digest.sha1` | the reference only documents `.sha`; `.sha1`/`.sha256`/`.md5` are honoured by the port (superset) |
| `path "file"` | the reference's `path` takes no arguments; the port additionally returns file info for a path (superset) |
| permissive extras | `slice`/`drop` on ranges, `to :date` from a plain string, variadic `min`/`max`, `distinct`, `none?` — accepted by the port, rejected by the reference |
| tasks / threads | `.async`, `.parallel`, fiber-based helpers are accepted attribute-wise but not executed concurrently |
| `inspect` | returns the formatted string; the reference prints it as a side effect (and prints a slightly different layout for dictionaries) |

### Reference source vs the bundled binary (0.10.1-dev+43)

The reference build used for probing does not faithfully implement the upstream source it
nominally tags. Known cases, all probed byte-for-byte against the binary:

| construct | reference binary | the port (= upstream source) |
| --- | --- | --- |
| `unset` inside a function frame | frame is **never** rolled back on exit — the deletion leaks out (`W2`-class probes) | rolls back (upstream `UnsetSym` semantics) |
| `with` closure (store or pure body) created at top level, evaluated inside a function | captured/stored word leaks into the global scope (`outer`/`kit`), flipping if any other store is added to the function — order-dependent (`with4`/`with5`/`with15`) | rolls back to the frame's saved value (`rebound`) |
| Doc page blocks 86/87/91/92 | the binary itself infinite-loops | runs fine |

The port deliberately implements the **source** semantics; divergences are listed per
probe in `docs/PROGRESS.md`. A `with`-closure whose body is store-only also prints a
bare newline (`print blk`), matching the binary.

In addition, the port executes the two official documentation pages **byte-identically**
(see the *Current progress* section); every remaining block that cannot run is
catalogued in [`tests/docpages/overrides.json`](tests/docpages/overrides.json) with the
reason (documentation bugs — most of which the reference binary also fails or hangs on —
page-order artifacts, and features not yet ported).

---

## 9. Roadmap (highest value first)

1. ~~Benchmark parity~~ — done: 338/338 on the examples the reference passes, kept green
   on every change; the doc pages are now a second gate (`tools/doc_examples.py`).
2. **Speed**: compile single-statement loop bodies (`select`/`map`/`loop`) into integer
   expressions — target ~0.3 µs/iteration, which puts every example comfortably under
   the 20 s budget (an `enumerate 1..10_000_000 => odd?` probe still times out).
3. **Port the remaining 106 census-failing builtins**, cheapest first: colour
   predicates, quantity introspection, `store`/`read.stream`, `to :bytecode`,
   `rename`/`symlink`/`permissions`, and the `execute.async`/`serve`/`listen` task
   runtime (which also unblocks `execute.stream`, `take` on streams and `unplug`).
4. **Semantic polish**: multi-line `->` capture (needs newline-aware parsing),
   `date - date` → `:duration`, `truncate`/`sample.size` edge cases. Also the
   `same?`/`type` corners.
5. **Subsystems**: sockets/HTTP, sqlite, fibers/tasks, UI (`Ui.nim` out of scope).
6. **Repository hygiene**: add a `LICENSE` file (the repository currently ships none),
   decide the distribution/versioning story, and tag a first release.
