# Pyart changelog

Work log for the port, in the spirit of [Keep a Changelog (zh-CN)](https://keepachangelog.com/zh-CN/1.1.0/):
newest first, dated entries, grouped under **变更** (changed/implemented), **修复** (fixed),
**测试** (verification) and **新增** (new) where applicable. Pyart has no tagged releases yet,
so entries are dated rather than versioned; each entry records what was done, why, how it
was verified, and which gates re-ran green.

[`docs/PROGRESS.md`](PROGRESS.md) remains the detailed session-by-session log. Entries
dated 2026-11-30 … 2026-12-01 marked _(backfilled)_ were reconstructed from it for
completeness.

---

## 2026-12-13 — `.art` site-packages, `foreign` capability audit, wrappers, one-declaration vocabularies

Follow-up to the v3 design (five-point review, `docs/EXTENSION_PLAN.md` §11).

**新增** — bare `import 'name!` now resolves installed **Arturo** libraries
(`<name>.art`, `<name>/info.art`) alongside Python ones in `~/.arturo/lib` and
every `ARTURO_PATH` entry; explicit file paths keep priority; `import.lean`
lifts newly defined symbols into a dictionary and removes them from scope.
`import.only:` / `.as:` on a Python module now select and rename words with an
inferred signature (`inspect.signature` + annotations), each with an `info.get`
signature and a runnable example — see `docs/WRAPPING_REVIEW.md`.
`ARTURO_PYTHON_LIBS=numpy,tkinter` is an env-var equivalent of
`Interpreter(python_libs=[...])` for CLI / REPL use.

**修复** — `to_arturo` narrows declared return types through Python
converters and normalises `numbers.Number` subclasses (`numpy.int64`,
`numpy.float64`, `Decimal`) for `:any`; `marshal.coerce_return` no longer
stringifies unknown objects, it returns a live `:python` reference;
`get_value` / `set_value` handle Python `__getitem__` / `__setitem__`; the
`;;` doc-comment parser moved to `arturo/reflection.py` so `@pyword`,
`foreign` and `import.library` produce identical metadata; `import`'s
`@pymeta` block was moved after its helpers so `info.get 'import` exposes
its signature again.

**验证** — `tests/test_foreign_capability.py` (13/13) audits that `foreign`
can bind functions, kwargs, constants, classes, bound methods, subscripts,
iterators, `callback`, exceptions and type checks, and documents the hard
boundary: arguments are values, blocks are inert data, no evaluator access.
No standard library was rewritten. `examples/wrappers/` wraps `numpy` 2.4.6
(in a venv), `statistics` and `tkinter` (stand-in module where `_tkinter` is
absent); `tests/test_wrappers.py` 5/5. arturo-blender offline fake-`bpy`
gates are byte-for-byte the same as the `HEAD` baseline (`run_offline` 36/2,
`run_embedded` 56/3, `check_vocab` 问题 0/提示 2, `check_vocab_docs` PASS
123/123), i.e. no regression. New documents: `docs/FOREIGN_CAPABILITY.md`,
`docs/WRAPPING_REVIEW.md`.

**门禁** — `test_language` 163/163, `test_foreign` 16/16,
`test_foreign_capability` 13/13, `test_libraries` 13/13,
`test_art_libraries` 8/8, `test_wrappers` 5/5, `test_pyword_parity` 3/3,
`test_repl_startup` 6/6, `tools/extension_docs.py` 18/18,
`tools/attrs_audit.py` clean, `compileall` OK.

---

## 2026-12-13 — Python-native `foreign` / `import.library` extension ergonomics

Implemented the v3 design in `docs/EXTENSION_PLAN.md`: one Arturo-style word
(`foreign`) binds a Python callable as a `:function` value, `callback` is the
reverse direction, and `import.library` is an attribute of `import` (bare name
from `~/.arturo/lib`, `.py` file path, package folder path, or stdlib module).
`~/.arturo/repl.art` keeps upstream `console.art` semantics; pyart adds
`~/.arturo/repl.py` for Python preset functions. Every new function carries an
inline signature and runnable `;;` examples.

**新增** — `arturo/native.py`, `arturo/builtins/native.py`, a `:python` value
kind, `get_value`/`set_value` path hooks, the `ast.nim:449` arity special case,
`Interpreter(python_libs=…, dispatch=…)`, live REPL introspection,
`examples/lib/`, three test files and `tools/extension_docs.py`.

**设计取舍** — the trailing `!` (Arturo's `opExec` execute marker) is the
answer to words installed at run time not having an arity in the same compiled
block; a compile-time signature pre-scan was considered and deleted rather
than inventing a second mechanism. `scifx/arturo-language-skill` documents this as the standard
`import "pkg"!` rule; pyart's own `ast.py` already lowers `!` to a `do` node.

**测试** — `tests/test_language.py` 163/163, `test_foreign.py` 16/16,
`test_libraries.py` 11/11, `test_repl_startup.py` 6/6,
`tools/extension_docs.py` 18/18, `tools/attrs_audit.py` clean,
`compileall` clean; the 7 new builtin examples all run under
`tools/examples_check.py` (its remaining failures are the pre-existing
upstream `dummy`/unimplemented-word examples).

## 2026-12-02 (verify) — the seven light modules, re-proved by value

Round scope so far was `Collections` + `Iterators`, but "registered" had been
standing in for "correct" in too many reports. Arithmetic, Bitwise, Crypto,
Logic, Numbers, Strings and Dates were therefore re-verified against the
upstream `info` examples themselves: **306 of 422 documented values** now
assert-green, with **76** differences pinned to a catalogued upstream doc
defect (`docs/UPSTREAM_BUGS.md` §7) and **40** recognised as documentation
notation rather than values.

**修复** — three ways the instrumentation itself had been lying:

* `tools/example_assertions.py` dropped every `;` statement whose expectation
  was not a trailing comment, so ten builtins (`and? or? not? outdent strip
  translate` …) produced **zero assertions** while reporting success. Silent
  now fails, and the summary states the coverage per builtin
  (**126 of 134**, the remaining 8 named with reasons).
* a `code` line followed by `; => value` produced no step at all.
* `DOC_DEFECTS` was a dict with duplicate keys, so `acsech`'s §7a pin had
  silently disappeared for a whole round. It is a list now, and §7b/7e/7h/7i/7j
  waivers are pinned as `(documented, actual)` pairs on both sides.

**修复** — the date *dictionary* differed from `newDate`
(`src/vm/values/value.nim:552`) in four ways: a twelfth `timestamp` key (only
in `scifx/Arturo-Future`), `d\Day`/`d\Month`/`d\nanosecond` raising
*Key Error*, and `d\utc` returning a naive `:date` instead of the signed
`7200` offset in seconds. `d\days` was right (0-based yearday) but untested;
`tools/datearith_parity.py` pins all eleven keys now.

**测试** — `example_assertions` 306/422 · `datearith_parity` 15/15 ·
`module_examples` 239/239 · `signature_audit` 134/134 · `attrs_audit` clean ·
`test_language` 163/163 · `ensure` 19/19 · `types` 15/15 · `methods` 17/17 ·
`doc_examples` 87/96 (9 overridden, 0 failed).

---

## 2026-12-02 (fix) — Unicode identifiers in `;;` doc comments

`info` silently dropped every doc-comment field whose key, option name or `:type`
name was non-ASCII: `parse_user_doc_comments` and `_parse_options` matched
`[A-Za-z_][A-Za-z_0-9?-]*`, so a Chinese vocabulary table produced an `info`
block with no description and no options. The four patterns now use
`[^\W\d][\w?-]*` / `:[^\W\d][\w?]*` under `re.UNICODE`, matching the
parser, which has always accepted Unicode words.

`codify.is_identifier` (`^[A-Za-z_][A-Za-z0-9_]*$`) is deliberately left alone:
it ports upstream's `isIdentifier` (`printable.nim`), which is ASCII-only by
design, so `codify` keeps quoting a `#[摩擦: 1]` key exactly as the reference
does.

**修复** — `arturo/reflection.py`: doc-comment key, option name, `returns:`
type list and option `:type` list all accept Unicode identifiers.
**测试** — new `tests/test_language.py` case (`摩擦` function with a Chinese
option and description). Gates: `tests/test_language.py` **163/163** ·
`tools/official_tests.py` **52/80** · signature diff **0/61**.

---

## 2026-12-02 (library) — Collections + Iterators parity: `:bytecode`, attribute audit, truthiness split

_Target for this round: the two official suites `unittests/lib.collections.art` and
`unittests/lib.iterators.art`, end to end — not just the names they exercise._

Gates: `tests/test_language.py` **162/162** · `tools/official_tests.py` **52/80**
(from 51) · both target suites green · upstream source `b67edc9` (rev 179) as the
semantic reference, the bundled `0.10.1-dev+43` binary as a second opinion only.

### 新增

- **`:bytecode`** (`arturo/bytecode.py`, new). A port of `vm/opcodes.nim` (209
  opcodes) plus the encoder from `vm/eval.nim`: the constant pool with
  `indexOfValue` de-duplication, the three shorthand families in
  `addOpWithNumber` (`opPush0..13`, `opStore0..13`, `opLoad` + byte, long form
  `oper+1` big-endian), the inline constants (`opConstI1M`/`I0..I15`, `F1M`/`F0`/
  `F1`/`F2`, `BT`/`BF`/`BM`, `S`, `A`, `N`) and the 47 builtins that carry a
  dedicated opcode. `to.intrepid :bytecode [print "hello"]` is `32 189 224`
  (`opPush0`, `opPrint`, `opEnd`) — the byte sequence the official `.res` expects.
- **`Bytecode` value** (`values.py`): `data` is the constant pool, `code` the
  instruction stream. `get`/`\` expose both (`bt\data`, `bt\code`,
  `get bt "code"`, `bt\["data"]`), and a `#{data: .. code: ..}` dictionary
  converts back through `to :bytecode`.
- **`bytecode?`** — was a stub; now a real predicate (the generated
  `_PREDICATES` family).
- **Constant folding** (`ast.py`, upstream's `optimizeArithmeticOp`): a call on
  two numeric constants becomes the folded constant. `div`/`fdiv` need care —
  Arturo's `/` is integral only while *both* operands are integers, so folding
  had to branch on the operand kinds (`1 / 2` → 0, `1.0 / 2` → 0.5).
- **`dictionary.with` / `.lower`** (`collections.py`): embed the current value of
  the named symbols, and lowercase all keys.
- **`select.n` with no match** now yields `null` (upstream pushes `VNULL`), and
  `get`/`set` declare their `.field` attribute.

### 修复

- **`filter.first`/`.last`, `select.first`/`.last`/`.n` over ranges and blocks** —
  result ordering, group capture and the `.last` reverse walk.
- **Truthiness split.** Upstream tests conditions with `isTrue`/`isFalse` (a
  `:logical` flag only) in `select`/`collect`/`enumerate`/`some?` and
  `filter`/`every?`/`ensure`, while `if`/`while` keep the lenient test. Both are
  now implemented separately, including the fused-comparison fast path that
  skipped the flag test (`every? [1 2] [x][x = 5]` was answering `true`).
- **`every?`/`some?` short-circuit** on the right flag (`isFalse` resp.
  `isTrue`), so `null` counts as "not false" for `every?`.
- **`ensure`** tests `isFalse` (upstream: `if isFalse(stack.pop())`), so
  `ensure -> 1` passes instead of raising.
- **`pop`** only accepts literals/path literals (upstream's `{Literal,
  PathLiteral}`); `pop [1 2 3]` is a Type Error. **`max`/`min`** take blocks and
  ranges only.
- **`sort.by`** on plain data: there is no field to fetch, so the item itself is
  the key; a dictionary missing the field sorts as `null` instead of raising
  (`sortedByKey` never fails on a missing key).
- **Symbol aliases bind at tree-generation time** (`32047c6`): an alias call is
  baked to the function captured when the tree was built (`Node.bound_fn`), and
  its arity comes from that function — the four run-time re-reads are gone.

### 测试

- `lib.collections`: 137 topics, **all identical** to the golden `.res` (the
  suite previously died at line 481 on `:bytecode`, so 800 lines of expected
  output had never been exercised). Verified topic by topic against both the
  golden file and the reference binary.
- `lib.iterators`: **green** in the official runner (193 lines, byte-identical
  apart from the missing final newline in the `.res`).
- All 61 builtin signatures in the two modules compared field by field against
  `src/library/{Collections,Iterators}.nim`: **0 differences** (argument names,
  accepted types, attribute names and their order).
- All 61 documented examples run against the reference binary: 54 identical (the
  rest are `shuffle`/`sample` randomness and `unique.id`'s random suffix).

### 备注

- **`:iterator` is not an upstream feature.** No revision of `arturo-lang/arturo`
  has a `:iterator` type, `iterator?` semantics or a lazy stream value; the
  reference binary's `to :iterator` / `.iterator` come from the
  **scifx/Arturo-Future** fork. The doc examples that implied pyart had them were
  wrong and were removed; treating the feature as an extension is a decision, not
  an implemented port.
- The bundled reference binary is **older than the source tree** in one respect:
  string slicing (`take`/`first.n`/`reverse`) splits UTF-8 runes, while the source
  (`helpers/strings.nim`, `firstChars`/`lastChars`) is rune-correct. pyart follows
  the source.

---

## 2026-12-02 (docs) — documentation reorganization: changelog backfilled, README restructured, CONTRIBUTING.md added

_Docs-only stage; no code changes. Gates unchanged: test_language **141/141** · doc_examples rc=0 · benchmarks **338/338**._

### 新增

- **`CONTRIBUTING.md`** (root) — development contract in the style of the reference
  plugins: ground rules (the upstream *source* outranks the bundled binary when they
  disagree; evidence first; one fix per commit; stdlib only), the gate commands, how to
  work against the reference binary, commit/changelog conventions, and an issue-filing
  checklist. The README development section now points here.
- CHANGELOG format header — [Keep a Changelog (zh-CN)](https://keepachangelog.com/zh-CN/1.1.0/)
  conventions; entries dated rather than versioned (no tagged releases yet);
  `docs/PROGRESS.md` keeps the detailed session-by-session log, and entries marked
  _(backfilled)_ were reconstructed from it for completeness.

### 变更

- **`docs/CHANGELOG.md` backfilled to completeness.** Stages that existed only in
  `PROGRESS.md` now carry dated entries with verification numbers: the 2026-11-30
  differential census (802 cases), the 2026-12-01 census follow-up (complex math, regex,
  `ChunkSeq`, `fold` rewrite, literal in-place mutation), the doc-page gates +
  `constructor` + iterator-parameter shadowing + `sort.by` on objects round, the
  end-to-end doc-page parity round (byte-identical pages), the Stage-10 scope-frame
  round (`unset`/`with`/closure print) and the post-stage-10 census-harness repair
  (identical 668/775), plus an Initial port entry.
- **`README.md` restructured** into numbered sections (1 Status at a glance →
  9 Roadmap) with a contents line; badge row fixed (141/141 tests); the broken
  standard-library coverage table repaired (header row was missing, intro line
  duplicated); stale test counts corrected; a License section added (MIT,
  user-confirmed).
- **`LICENSE`** added — MIT (per maintainer; the repository previously shipped none).
  Copyright line: `Copyright (c) 2026 scifx`.

---

## 2026-12-02 — Iterator builtins implemented; `set`-store push leak; attribute-table leak; in-place binop fusion

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338 (with the documented 60 s timeout)._
_Verified against the upstream acceptance suite `tests/unittests/lib.iterators.art` (master @ 6a83c208, 223 ensure blocks, executed under a try-wrapped harness at `/tmp/lib.iterators.count.art`)._

Triggered by the PR-2287 ("Make iterators faster (again)", merged 2026-11-12) review, with the standing rule: verify upstream's claims and pyart's gaps in a minimal sandbox first, adopt what measures better, keep what does not. The iterator-part semantics changes (`filter.first`/`.last`, in-place block iteration, multi-parameter group stop) are deliberately **not** in this round.

### 修复 (fixed)

- **`set` (path-label store) pushed its value on the VM value stack.** `this\name: value` lowers to a `set` call, which `_exec_root`/`_stmt_push` treated as an ordinary builtin — unlike `store`, which pushes nothing. The value leaked into `@[ ... ]` collectors: `dogs: @[to :dog ["Dex"]! to :dog ["Rex"]!]` collected four items (`"Dex"`, the object, `"Rex"`, the object) instead of two, and a later `loop dogs 'd [ ... ]` iterated the string elements and died with `Value Error: cannot convert literal to integer`. `set` now joins the no-push set in both the interpreter statement rule and the compiled statement plan, matching upstream `opSet`. After the fix pyart prints 2 for the collector case, matching the reference binary. Gate: 2 new cases.
- **Iterator attribute state leaked across calls.** A declared-but-unimplemented attribute was accepted by the signature parser and never popped, so the next call that *did* read attributes saw the leftover: `filter.first:2 1..10 => odd?` then `select 1..5 'x -> true` printed `[1 2]`. `_run` now pops `first`/`last`/`parallel` at entry; `select`'s `.n` and `.first`/`.last` fast paths pop `.parallel`/`.forever` and now also honour `.with:'i` (previously accepted, ignored *and* leaked); `arrange`/`collect`/`maximum`/`minimum` consume theirs via their own fixes below. Note: the leak is *consumed locally*, not cleared globally — sticky attributes stay sticky by design.

### 变更 (implemented / changed behaviour)

- **`arrange` never sorted** — it returned the raw action results in collection order. Now a stable ascending sort by the action's key (`compare()`, so strings and mixed kinds order like everything else), `.descending` for reversed keys, `.with:'i` for the 0-based index. Verified against upstream's arrange ensures and the reference binary.
- **`collect` was a stub** — appended raw action values, never inspected the predicate. Now: plain `collect` keeps items while the condition holds and stops at the first falsy item; `.after` skips until the condition first holds, then collects every remaining item (the first truthy item included); `.with:'i` binds the index. Verified against upstream's collect ensures and the reference binary.
- **`maximum`/`minimum` ignored the action entirely** — they returned the raw max/min of the items via a shared aggregate helper (which contradicted pyart's own doc examples: `maximum 1..10 'x -> size factors.prime x` printed 10 instead of 8). Replaced with a shared `_extrema`: keys compared with `compare()`, `.with:'i` binds the index, `.value` returns `[item key]`, **empty collection now returns `null`** (was `0`). The `_aggregate` import is gone (`sum`/`product` keep their own copies).
- **In-place integer binop fusion on ticked symbols** — like the `inc`/`dec` fusion, `add|sub|mul|shl|shr` and `div|mod|pow` on `'a <int-expr>` compile to a fused read → guard → compute → `ctx.set`; non-integer operands and missing symbols keep the generic path (float/quantity semantics and zero-divisor `Arithmetic Error` unchanged).

### 测试 (verification)

- test_language **141/141** (was 111; +30 gate cases covering the fixes, expectations cross-checked against the reference binary)
- doc_examples rc=0 (nutshell 16/16; language 87/96, 0 failed) · benchmarks **338/338** (`--jobs 4 --timeout 60`)
- upstream iterator suite (try-wrapped per ensure): **76 → 54 failures**, and the harness now runs to completion (**rc=0**; it previously died at line 443 from the `set` leak). The remaining 54 are all accounted for:
  - 44 × `filter.first`/`.last` — not implemented in pyart (iterator part, deferred)
  - 1 × select on a dictionary (deferred)
  - 5 × `.first`/`.last` multi-parameter group-stop semantics (P3, deferred)
  - 1 × mutating the iterated block during iteration (`emptied`, P1, deferred)
  - 3 × dog/object method dispatch inside iterator bodies (`loop dogs 'd [ d\hi ]`) — a **master-only** runtime semantic; pyart matches the `0.10.1-dev+43` reference binary on all of them (`<method>` values). Adopting it is a language feature, not a bug fix.
- En route correction: the collect/max-min fixes were first split with a scripted hunk revert that leaked duplicate sections into the smoke commits; both were re-created cleanly before push (history rewritten locally, never pushed in between). Gate failures caused by wrong expectations in the new cases were caught by the runner and fixed before push; one pipe-masked exit code slipped a commit through mid-way, fixed by re-checking and `amend`.

---

## 2026-12-02 — `inc`/`dec` on a ticked symbol: fused into compiled loops

_Baseline before this stage: gates 111/111 · doc_examples rc=0 · 338/338 (with the documented 60 s timeout)._

User-measured: the canonical 10M-iteration benchmark
(`benchmark [ a:0 loop 0..10000000 'x [ inc 'a ] print a ]`) took ~14–20 s in
pyart vs ~4 s in equivalent Python and ~0.7 s in the reference binary.

Profiling (`cProfile`, 1M iterations) showed 22M Python calls per 1M loop
iterations, dominated by the per-statement generic call chain for `inc 'a`:
`_dispatch` → `_inc` → `inplace` → `inplace_target` (2 closures allocated
per call) → `ctx.get` → `_add_values` → `_num_pair` → `to_number` x2 →
`num_result` → `V.Integer(1)` allocated per call, plus a fresh `V.Integer`
for the result.

Changes:

- `arturo/ast.py` — new `_Compiler.try_incdec_store()`: `inc 'a`/`dec 'a`
  (single ticked-symbol operand) compiles to a fused read → integer add →
  `ctx.set` → box, with the pre-existing generic call as the fallback for
  every other case (non-integer value, missing symbol, path literal, hoisted
  context). `ctx.set` keeps the frame-undo record, so scope semantics are
  identical. `_pure()` no longer classifies in-place `inc`/`dec` on a ticked
  constant as pure (it mutates the symbol).
- `arturo/builtins/__init__.py` — `inplace()`: the `V.Literal` case builds one
  closure (not two) with a direct `ctx.get` call.
- `arturo/builtins/arithmetic.py` — shared module-level `_ONE` integer instead
  of allocating `V.Integer(1)` per call.

Result: the 10M-iteration benchmark runs in ~5.5 s on the same machine
(~3.7x), with cProfile showing 22M → 4.1M Python calls per 1M iterations.
Correctness spot-checks (float `a`, `dec`, in-function `while` scoping, `if`
guard, `b: inc 'a` value, `until [inc 'a] [cond]`) all match the reference
binary; `loop` parameter leak behavior matches (`x` is not bound after the
loop). Deliberately not done: skipping the per-iteration `syms[param]`
binding for bodies that don't mention the parameter — an `do "..."` inside
the body could read it, so the risk is out of proportion to the gain.

Gates after the change: test_language **111/111** · doc_examples rc=0
(nutshell 16/16; language 87/96, 0 failed) · benchmarks **338/338**
(`--jobs 4 --timeout 60`).

---

## 2026-12-02 — Pipe + labelled attribute: value no longer bound as positional arg

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338 (with the documented 60 s timeout)._

Upstream bug (reported in `scifx/Temp` `pyart-上游bug`, with a provided patch):
on a **piped call**, a labelled attribute's value (`.attr:value`) was bound as a
positional argument and the attribute stayed unset — silently wrong output.

- `arturo/ast.py` `_add_attribute()`: the pipe branch returned `self.pipe_parent`
  unconditionally, so after a labelled attribute no node stayed open for `_roll()`
  to absorb the following value. Now returns the attribute node when `is_label`
  (mirrors the non-pipe path). Fix from the report
  (`0001-pipe-attribute-label.patch`), verified against the reference binary.
- `tests/test_language.py`: 6 new regression cases (no-pipe attr, pipe single attr,
  chained attrs, boolean switch attr, flag+labelled mix, arithmetic attr value).
- Gates after the fix: test_language **111/111** · doc_examples rc=0
  (nutshell 16/16; language 87/96, 0 failed) · benchmarks **338/338**
  (`--jobs 4 --timeout 60`).

---

## 2026-12-01 (verify follow-up, backfilled) — census harness repair + post-stage-10 census

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338._

The census harness broke silently with the inline-metadata refactor: `docs_cases()`
enumerated `arturo.builtins.REGISTRY` without importing/installing the builtin modules,
and the empty registry made the tool print `no cases selected` — the recorded 589/802
predates the `builtin_docs.json` deletion and nobody noticed until now.

### 修复

- `tools/cross_check.py` — `docs_cases()` installs every builtin into a throwaway `Library`
  and reads the `@pymeta` `example` metadata off the registered functions (**777 cases
  enumerated, 775 run** after the `benchmark`-example filter). The heap-address normalizer
  now also covers `address:0x…` (no separating space).

### 测试

- Census after stage 10 (`--jobs 4`): identical **668** · both-error 40 · MISSING 31 ·
  MISMATCH 8 · EXTRA 11 · ref-timeout 14 · port-timeout 1 · both-timeout 2. The 802-case
  universe shrank with the inline migration (**802 → 777**), so the identical rate is not
  directly comparable with 589/802.
- MISMATCH residue is the documented class: `gamma#0` / `skewness#0` (1 ulp), `symbols#0`
  (documented superset), `sys#0` / `process#0` (identity), `shuffle#1` (RNG), `set#2`
  (documented port behaviour), `info#2` (the reference embeds the Nim declaration-site
  `line:`/`source:` fields; the port omits them deliberately — accepted divergence).
- Nutshell + language doc pages re-verified green: nutshell rc=0 16/16; language 87/96
  (9 overridden, 0 failed).

---

## 2026-12-01 (later still, backfilled) — Stage 10: `unset`, `with`, closure print semantics

_Frame-undo (scope restore) semantics round. Baseline before: gates 105/105 · doc_examples rc=0 · 338/338._

### 修复

- **`unset` inside a function now rolls back on exit.** A first touch of a symbol inside a
  function records the slot in the innermost non-inline frame, after which the symbol is
  popped — mirroring upstream `UnsetSym`. Before the fix the deletion leaked past the
  function's exit.
- **`print` of a store-only block no longer collects `store`/`let` statements** into its
  output — the same push rule as the VM. A first cut of this fix also filtered user/control
  calls, regressing the benchmark to **307/338** (truncated print lines); narrowing the
  skip to stores restored **338/338**. `with` closures whose body is store-only now print
  as a bare newline, byte-identical to the binary.
- **`with` closures pre-store captured words in the ambient scope** (frozen at creation
  time, like upstream's `FetchSym` at creation) — no private captured frame; the captured
  values stay frozen even if the ambient word is rebound later.

### 设计决策

- **Accepted divergence (documented, not replicated):** the bundled binary
  (0.10.1-dev+43) fails to roll back the function frame for symbols recorded via unscoped
  closure evals — a top-level-created `with`-closure evaluated inside a function leaves the
  captured/stored word visible at top level (order-dependent; contradicts the rev43 source,
  which replays the saved frame unconditionally). The port implements the **source**
  semantics and rolls back correctly. Probes `with4`/`with5`/`with15`; see `docs/PROGRESS.md`.
- **`using` audited, no change needed** — injection, nesting, leakless restore verified
  identical on both runtimes.

### 测试

- `test_language.py` **105/105** (re-run after each change) · doc_examples language
  **87/96** (9 overridden, 0 failed) · benchmarks **338/338** (`--jobs 4 --timeout 60`).
- `docs/BUILTIN_STATUS.md` regenerated: **536 declared / 427 implemented / 109 stubs**.

---

## 2026-12-01 (later, backfilled) — end-to-end doc-page parity vs the reference binary

_Both official pages now have **byte-identical output** to the reference binary._

### 修复

- **in-a-nutshell page**: full-file run diffed — identical (the docs-bug line
  `map 1..10 => [2*]` removed on both sides; upstream *hangs* on it, the port fails fast
  with a clean arity error). Two real port bugs found by this comparison and fixed:
  char ranges (`loop 'a'..'c'` iterated integer codes — new `CharSeq`; char ranges also
  print as `'z'..'x'` now) and `type`/`is?` on custom objects (prototype-based names).
- **language reference page**: cumulative page (81 runnable blocks, page order, REPL
  prompts stripped) diffed — 8 stdout lines, identical. Excludes the 9 overridden blocks
  (docs bugs / page-order artifacts / not-yet-ported), blocks 67/70 (documented-failure
  examples; both runtimes fail the same way) and blocks 86/87/91/92, where **the reference
  binary itself infinite-loops** (an iterator/arrow parameter shadowing a user function);
  the port compiles the iterator body with clashing function symbols hidden, mirroring
  upstream's `evalIteratorBody`.
- `execute.stream` now raises a clear `Not Implemented` instead of silently returning the
  whole output to be looped character-by-character (it also made a real `ping` call).
- `log 0.0` now returns `-∞` (was `nan`), matching the binary.

### 测试

- nutshell: byte-identical; language: cumulative diff — identical on runnable content.
- 802-example census improved to **589 identical / MISSING 106 / both-error 65 /
  MISMATCH 8 / EXTRA 15 / ref-timeout 16 / port-timeout 2 / both-timeout 1** (previous
  recording: 551 / 139 / 66 / 8 / 15 / 17 / 3 / 3). The 16 ref-timeouts are hangs *of the
  reference binary itself*; the port errors out fast instead.

---

## 2026-12-01 (backfilled) — doc-page gates, `constructor`, iterator parameter shadowing, `sort.by` on objects

_Focus shift (user directive, 2026-12-01): first make the port pass everything in the two
official doc pages, keep core/axioms first, reflection is the core._

### 新增

- **`constructor` builtin** (`builtins/types.py`): generates an `init` method from a
  parameter list (e.g. `init: constructor [name :string]`), including an `ensure`
  type-check line like upstream's `newMethodFromDefinition`; ungeneratable shapes raise a
  clear error. Verified end-to-end (`to :person ["John"]!` prints `Hello John`).
- **`tools/doc_examples.py`** executes the Language reference **cumulatively in page
  order** in one interpreter, stripping REPL transcript markers (`> `).

### 修复

- **Iterator parameters now shadow same-name functions** (upstream `evalIteratorBody`):
  the compiled fast loop hides clashing function symbols (both their `user_arities`
  entries and symbol values) for the protected region, restoring them afterwards.
  Previously `select 1..10 'x [even? x]` could die with `Name Error: Identifier not found`.
  Doc blocks 86/87/91/92 now execute.
- **`sort.by:'field` now works on objects** (upstream `sortedByKey`): the key is fetched
  from every item and items are sorted by `cmp` of the fetched values (objects *and*
  dictionaries). Found via `rosetta/kernighan large earthquake problem.art` (output was
  CostaRica instead of Krakatoa). Re-verified **338/338**.
- **Parser**: bare backtick + `:` builds a `:pathlabel` (member-set path).
- **Object ordering/print hooks** never received `ev`, so object ordering silently
  no-op-ed; `compare`/`ToStringM` now thread `ev` everywhere.
- **Reference toolchain restored** (`scifx/arturo-language-skill` → `/tmp/arturo-skill`,
  bundled `arturo 0.10.1-dev+43`): smoke byte-identical; verify-rules **39/39**.

### 测试

- `test_language.py` **105/105** · doc_examples nutshell rc=0 **16/16**; language
  **87/96** (9 overridden with recorded reasons: doc bugs, page-order artifacts,
  not-yet-ported features; 0 failed) · benchmarks **338/338** (one transient regression
  from the `sort.by` object bug — fixed, re-verified).
- Census re-run with the toolchain: **589 identical** / MISSING 106 / MISMATCH 8 /
  EXTRA 15 (see the parity entry above).

---

## 2026-12-01 — `:environment` (`env`) is a live view; reference-verified

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338 · reflection sweep 554/0/85._

`env` previously returned a **fresh snapshot dictionary** of `os.environ` on
every evaluation: writes never reached the process environment (child
processes saw nothing), reads did not reflect fresh state, the missing-key
case crashed with a runtime `Key Error`, and `type env` reported
`:dictionary` instead of upstream's `:environment`.

Now (all of it verified against the reference binary):

- `values.py::_EnvironView` — a `MutableMapping` live view of
  `os.environ`: values materialise as `:string` on every read; writes go
  straight through (child processes see them); `null`/`nothing` writes
  delete the variable; deletes are forgiving.
- `env` returns `V.Environment()` (live); **`new env` returns a detached
  `:environment` snapshot** that ignores later writes (matches upstream
  `new env` → `:environment`), special-cased in `copy_value`.
- Accessor wiring: `get_value` (missing key → `:null`, upstream),
  `set_value` (write-through / delete), live `keys`/`values`/`size`,
  `hasKey?`/`key?` (dictionary-like), `remove.key` (write-through delete),
  `inspect`/`dump` rendering, `seq_of`/iteration, equality and printing.
- Plain-dictionary missing keys **still raise Key/Index Error**
  (reference-aligned; unchanged on purpose).
- `extend` explicitly rejects `:environment` (upstream requires
  `:dictionary` there; the port fails deterministically with a Type Error
  instead of silently writing into the process environment). A probe of the
  upstream form `extend 'env …` hangs in the reference binary; the port's
  deterministic rejection is deliberate.
- Reference-verified end to end: `/tmp/env_probe.art`, `/tmp/env_full.art`,
  `/tmp/env_full2.art` — identical output to the pinned binary on every
  step the reference also accepts (`hasKey?` is a port-only extension with
  no reference counterpart).
- Gates after the change: test_language **105/105** · doc_examples rc=0 ·
  benchmarks **338/338** (+38 reference-cannot-run) · reflection sweep
  **554/0/85**.
- Accepted, documented deviations: extension words (`distinct`/`total`/
  `clip` …) iterate environment as a dictionary (no oracle); `keys` count is
  launcher-dependent (port process sees `LC_CTYPE`, 18 vs upstream 17);
  `remove.key 'env 'X` is port leniency (upstream unverified).

---

## 2026-12-01 — builtin_docs.json removed; all metadata inline (full migration)

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338._

User directive: `builtin_docs.json` is not needed; after the full migration it
and every remnant must be gone ("确保现有全量迁移后，移除 builtin_docs.json 遗留").
The 408-record snapshot is deleted, along with `tools/build_builtin_metadata.py`.

What was migrated inline instead (nothing was silently dropped):

- **Implemented words**: descriptions/returns/param types/examples were
  already inline since Stage 3. The words that still needed their docs-JSON
  `example:` are now complete: the 25 trig/`cbrt`/`gamma`/`log10`/`exp10`
  factory entries (`_MATH_META` in `numbers.py`), the 29 generated type
  predicates (`_PREDICATE_META` in `types.py`, registered through
  `@pymeta` instead of bare `REGISTRY.setdefault`), `positive?`/`negative?`
  (upstream `:integer :floating :complex :rational` param list), the 7
  weekday predicates, and the 64 generated quantity-signature predicates
  (param renamed to upstream's `value`, example now emitted from the same
  `PROPERTIES` row that generates the word - e.g. `angle? 5`rad` — and the
  false `(pyart extension)` label removed). Verified programmatically:
  **0 implemented words lost their docs description or example**.
- **Stubs** (113 words): `info.get` previously showed the upstream contract
  from the JSON. That contract is now embedded inline at the stub factory as
  `_STUB_UPSTREAM_META` (63 entries: args with names+types, description,
  returns, example, `module`), migrated verbatim from the pinned snapshot.
  Stubs are clearly labeled in their `description` ("'x' is not implemented
  yet in the Python port (upstream: ...)"), expose **no attributes**
  (unchanged strict rule), and their `module:` is the upstream module they
  would port (`module:` record-keeping only). Stubs with no upstream record
  (Chinese aliases etc.) show "not implemented yet" only.
- **Reflection** (`arturo/reflection.py`): no external store remains.
  `module:` is derived from the implementing `arturo.builtins.<submodule>`
  (this port keeps the upstream module split 1:1, e.g. `numbers.py` →
  `Numbers`), overridable inline via `@pymeta(module=...)`; stubs without an
  embedded record omit it. `line:` and `source:` are **removed** (the JSON
  carried a uniform placeholder - `line:172` for every word).
  `_attribute_specs` no longer merges docs types/descriptions; declared
  attributes carry only their inline spec (all 2026-11-30 hand audits were
  `{...}` form, so nothing degrades).
- **REPL** (`arturo/repl.py`): `help`/`lookup`/completions/hints read the
  inline `@pymeta` metadata on the library `Function` (`_inline_doc` /
  `_inline_params` / `_options_dict`); `_builtin_docs()` and the JSON cache
  are gone. `lookup`-by-type now filters on inline param/returns types.
- **Tests/tools**: `test_language.py` runs the inline examples of the
  Reflection-module builtins (was: the docs-JSON Reflection records);
  `tools/cross_check.py --from-docs` diffs inline `@pymeta` examples;
  `tools/audit_upstream_library.py` no longer compares against the snapshot
  (its "Source signature alignment" section is removed - there is no pinned
  source of truth in-tree anymore).
- **Docs**: EXTENDING.md resolution order rewritten (inline → arity
  fallback, no JSON step), README row updated, PENDING_FIXES marked resolved;
  CHANGELOG/PROGRESS history entries are left as history.

Verification:

- `tests/test_language.py` 105/105 · `tools/doc_examples.py all` rc=0 ·
  `benchmarks/run_examples.py --jobs 4` **338/338** (+38 reference-cannot-run)
- reflection sweep: 554 registered words resolve, 0 errors, 85 attrs-exposed
- `info.get` vs reference binary for all 522 shared words (29 pyart-only
  names excluded): **321 byte-identical** after normalizing `address:` and
  dropping the removed `line:`/`source:` fields; 112 labeled stubs; 7
  weekday examples corrected (upstream's examples were copy-pasted between
  the seven words); 82 strict-exposure differences (pyart hides declared-but-
  unimplemented upstream attrs - by design) discussing only the `attrs:`
  field modulo two pyart-local names (`module`/`export` → `Modules` vs
  upstream `Core`) and cosmetic example re-indentation (17 words). The
  pre-existing `clip` extension (collection clamp) shadows upstream's
  unimplemented `clip` (clipboard, Ui) - unchanged, still labeled
  "(pyart extension)".

Known, deliberately accepted losses: `line:`/`source:` (were placeholder
text), and upstream's `example` for the 49 stub words whose pinned docs
records lacked one (nothing to migrate).

---

## 2026-12-01 (backfilled) — differential census follow-up: complex math, regex, multi-param iterators, `fold`, literal in-place mutation

_Gates re-verified after these fixes: test_language **105/105** · verify-rules **39/39** ·
smoke byte-identical · benchmarks **338/338** (after the `fold` seedless-default fix)._

### 修复

- **Complex arithmetic** — module-level `_sqrt`/`_log` helpers were shadowed by the
  same-named builtins, crashing every complex trig/hyperbolic call; renamed `_csqrt`/`_clog`,
  `sqrt` handles complex, `ln` is a dedicated implementation (`0 → -inf`, `<0 → nan`),
  `log` complex / `exp` complex, outputs agree with the binary to ~1 ulp.
- **Regex engine** — Arturo regexes are PCRE-flavored; pyart compiled them with Python's
  `re`. `V.Regex` now translates PCRE → Python (`(?<n>…)`/`(?'n'…)` → `(?P<n>…)`,
  `\k<n>` → `(?P=n)`, atomic groups → non-capturing, possessive quantifiers → greedy);
  `match.capture.named` byte-identical; `attr_true` popped the attribute stack once per
  call — hoisted out of match loops.
- **Multi-parameter iterators** — `map 1..6 [x y] …` previously left `y` unbound. New
  `ChunkSeq` lazily groups any sequence into blocks of *k* (ranges stay lazy, trailing
  partial groups dropped); `.with:'i` now works for `chunk`/`cluster`/`gather`/`fold`/
  `every?`/`some?` and a rewritten `enumerate` (upstream semantics: count of items
  satisfying the condition; the old chunk-returning implementation was wrong).
- **`chunk` vs `cluster`** — `chunk` groups *consecutive* runs; `cluster` groups
  *globally* in first-seen key order; both flatten pairs into each bucket and support
  `.value` (`[[key [items]] …]`); byte-identical to the binary.
- **`fold` rewritten to upstream semantics** — seedless default derived from the first
  element's kind (string → `""`, float → `0.0`, block → `[]`, else `0`), accumulator
  starts at that default; `fold.right` iterates in reverse with the accumulator as the
  trailing parameter; `.with:'i` matches the binary exactly.
- **Literal in-place mutation** — `union`/`intersection`/`difference`/`map`/`select`/
  `filter`/`shl`/`shr` on `'ticked` literals now resolve the target and store the result
  back (byte-identical to the binary).

### 测试

- Census 551 → **589 identical** (of the case universe at the time); the remaining
  MISMATCH classes are the documented ones (1-ulp floats, RNG, identity). Full census
  re-run was deferred to the follow-up (see above).

---

## 2026-11-30 — Stage 3: inline reflection metadata for every builtin; strict attribute exposure; full decorator migration

_Baseline before this stage: gates 105/105 · doc_examples rc=0 · 338/338._

User directive: one JSON bag cannot hot-plug and is against Arturo's design
philosophy; official Arturo declares everything in the function. All metadata
now lives next to the code:

- **All 285 builtin registration sites** in `arturo/builtins/*.py` carry an
  inline `@pymeta(...)` at the definition site, generated from the pinned
  upstream declarations (docs-driven args/returns/doc/examples). The three
  dotted JSON extensions and the 22 pyart extension words keep their existing
  decorators. `builtin_docs.json` remains for stubs (unimplemented words)
  and for `line`/`source` metadata — never for attributes.
- **Strict attribute exposure** (`_attribute_specs` simplified): an attribute
  is shown **only** when its word declares it. Every attribute exposure set
  was hand-verified per word on 2026-11-30 (`# attribute audit ...` comments
  list the hidden, unimplemented attrs at each site; restore by uncommenting
  once implemented). The docs-superset fallback is deleted.
- `pymeta(attrs=[])` hides all attributes (explicit); `attrs={...}` exposes
  exactly those, with inline types/descriptions. `@builtin(attrs=[...])` was
  stripped at every migrated site — one source of truth per word.
- Dead `export` registration in `core.py` (immediately overwritten by
  `modules.py`'s, zero references) removed.
- `pymeta(name=...)` parameter removed (was never read); the factories that
  passed it updated.
- Marshal/reflection: empty user `example` no longer shadows docs examples
  (gamma, sin); zero-arity words report `args:[]`; reflection sweep now finds
  **0 problems across all 554 registered words**; 85 words expose attrs.
- Pending-fixes catalogue moved into [`docs/PENDING_FIXES.md`](PENDING_FIXES.md)
  (permissions for env/environment work are explicitly deferred until after
  the elegance pass, per directive).

Files: `arturo/builtins/*.py`, `arturo/py.py`, `arturo/reflection.py`,
`arturo/builtins/__init__.py`, `docs/PENDING_FIXES.md`, `docs/EXTENDING.md`,
`docs/PITFALLS.md`.

Verified: 105/105 · doc_examples all rc=0 (16/16; 87/96 + 9 overrides) ·
benchmarks 338/338 · reflection sweep 0 problems.

## 2026-11-30 — Stage 2: `@pyword` / `@pymeta` reflection decorators; 22 extension words migrated; current pitfalls catalogued

_Baseline before this stage: `python3 tests/test_language.py` — 103–105/105;
`benchmarks/run_examples.py --jobs 4` — 338/338 (once, before migration)._

Adds the two decorator paths for turning Python functions into Arturo words
(`arturo/py.py`, `arturo/marshal.py`):

- **`@pyword`** — typed-annotation contract: positional params → positional
  args (arity for free), keyword-only params with defaults → attributes
  (valued or presence flags), first param `ev: "Evaluator"` → raw evaluator
  access. Annotations drive conversion both ways through `marshal.py`;
  errors are mapped onto Arturo error kinds; the word name is validated by
  round-tripping through the lexer.
- **`@pymeta`** — attaches the same reflection metadata (`param_types`,
  `doc`, attrs) to raw `(ev, args)` implementations and factory-generated
  words (trig table, quantity predicates, unit factories), and to dotted
  extension names (`parse.json` / `read.json` / `write.json`) which cannot be
  `@pyword` words (the lexer never produces a single dotted token).
- `Interpreter` picks up pending `@pyword` functions at construction;
  `register_python`/`install_pyword` register at runtime (bumps the library
  version so cached compile trees invalidate). `info.get`, `arity` and
  `symbols` all see the new metadata; plain Arturo `function` values now
  reflect `x:[:any]` from their doc record — **byte-identical to the
  reference binary** on probe `userdoc.art`.

Marshalling semantics change (gate-validated): a bare Python `None` return now
means **void** (nothing pushed); only `Optional[...]`/`Union[..., None]`
returns map Python `None` to Arturo `null`. This fixed `print newline`
("Not enough parameters — Cannot perform: print").

Fixes found on the way:

- `key?` called the renamed-away `_has_key` helper → `NameError` in 5
  benchmarks; new shared `_has_key_values()` (dictionary/object/environment),
  gates back to 338/338.
- `marshal.from_value` fed Python ints into an Arturo-Value path for
  `list[T]` hints on `:range` values → materialise as `V.Integer`.
- `reflection._signature_args` ignored pyword/pymeta `param_types` and
  user-function doc args (`args:[:[:nothing]]`); now honoured, reference-verified.
- `write`/`write.json` accepted any file argument (upstream: `:null |
  :string`); a dictionary path was stringified into a bogus file name
  (`[name:john ...]`, `[b:2]` strays observed). Now Type Error; `write.json`
  reports honest returns/union types.
- `BuiltinFunction` dead class removed; `system.py` `__future__` import removed.

Documents: README "Extending the library" rewritten for the new paradigm; new
[`docs/EXTENDING.md`](EXTENDING.md) (the full `@pyword`/`@pymeta` contract); new
[`docs/PITFALLS.md`](PITFALLS.md) (everything known to be broken/unverified
right now — to be fixed after the elegance pass, not before).

Verified: `tests/test_language.py` 105/105 · `tools/doc_examples.py all` rc=0
(16/16 nutshell, 87/96 language blocks, 0 failed) ·
`benchmarks/run_examples.py --jobs 4` 338/338 · agent-shell smoke matrix rc
identical on both runtimes (19 files) · reflection probes run against the
reference binary where the word exists upstream.

## 2026-11-30 (backfilled) — differential parity census vs the reference binary (802 cases)

### 新增

- **`tools/cross_check.py`** — replays every documentation example extracted from the
  upstream sources against both pyart and the reference binary (`--no-color`), classified
  as `identical` / `MISMATCH` / `MISSING` / `EXTRA` / both-error / timeouts. Census size:
  **802 cases**.

### 修复 (found by the census)

- Harness: cases invoked with a **relative** script path (upstream's own examples rely on
  it); normalizer absorbs variable-width hex heap addresses, ISO-8601 timestamps and the
  `nanosecond`/`timestamp` digits of `inspect` output.
- `info` rendering — byte-identical to the reference binary (ported `getShortData` +
  `wrapLines`; remaining diff: heap address only).
- builtin metadata extraction — `parse_attrs` now takes the first balanced `{...}` after
  `attrs =` (previously missed `when defined(PARSERS):` tables, e.g. `read`); regenerated
  `builtin_docs.json` (**408 records**; only change: `read` gains 17 PARSERS attributes).
- `encode.url` rewritten byte-wise to match upstream (`space → +` or `%20` with `.spaces`;
  `/` kept unless `.slashes`); verified identical.
- Objects vs `define` — methods no longer copied into the member table; member iteration
  order follows the `define` field order; `define` + `init` output byte-identical.
- `script` builtin — implemented upstream's `getScriptInfo()`; `inspect script` byte-identical.
- `discard` — now evaluates its argument and pushes nothing (was `Not Implemented`).
- Destructuring (`let`) rewritten to upstream's algorithm, incl. the single slice rule and
  all upstream error messages.
- `list` keeps the literal path prefix, sorts entries, gains `.relative`;
  `relative`/`absolute` ported with upstream's own quirks reproduced for byte-parity.
- `extract` gains the URL branch (scheme/host/port/user/password/path/query/anchor) and
  the Color branch (red/green/blue/alpha/hsl/hsv/hue/saturation/luminosity).

### 测试

- Census after these fixes: identical **551 / 802** (from 539) · both-error 66 ·
  MISSING 139 · EXTRA 15 · ref-timeout 17 · port-timeout 3 · both-timeout 3 ·
  MISMATCH 8 (all documented classes: 1-ulp, RNG, identity, superset).

---

## 2026-11-30 — Stage 1 (in progress): split `builtins/misc.py` into per-module files

_Baseline before this stage: `python3 tests/test_language.py` — 103/103;
`python3 tools/inventory.py` — 345 implemented / 206 stubs._

Upstream Arturo ships each standard-library module as its own file
(`src/library/*.nim`, declared with `builtin "name"`). Pyart had accumulated
files/paths/system/crypto/dates/JSON/import builtins in a single
`builtins/misc.py`. This stage moves each builtin to the Python module that
mirrors the official placement, and fixes two latent bugs found on the way.

### Module mapping (official `src/library/*.nim` → `arturo/builtins/*.py`)

| official module | pyart module | builtins moved |
| --- | --- | --- |
| `Files.nim` | `files.py` (new) | `read`, `write`, `exists?`, `file?`, `directory?`, `delete`, `copy`, `move` |
| `Paths.nim` | `paths.py` (new) | `absolute`, `absolute?`, `extract`, `list`, `relative` |
| `System.nim` | `system.py` (new) | `arg`, `args`, `execute`, `exit`, `pause`, `process`, `script`, `superuser?`, `sys`, `terminate` |
| `Crypto.nim` | `crypto.py` (new) | `crc`, `digest`, plus `encode`, `decode` moved from `strings.py` |
| `Core.nim` | `core.py` | `module`, `import`, `export` |
| `Reflection.nim` | `reflection.py` (new) | `standalone?` (from `misc.py`), plus `info`, `arity`, `inspect`, `methods`, `attr`, `attrs`, `attr?`, `symbols`, `stack`, `benchmark` (from `core.py`) |
| `Dates.nim` | `dates.py` | `now`, `leap?` |

`timestamp` changed semantics to match upstream `Files.nim` (takes a file
path, returns a date dictionary with `created`/`accessed`/`modified`). The
previous pyart behavior (date → unix seconds) was not used anywhere in the
repository and did not match the official `timestamp` declaration, which is
what the official `lib.files` test exercises.

### Pyart extensions (no official counterpart, kept for compatibility)

- `system` (in `system.py`): returns `[os arch]`. Official Arturo has `sys`
  instead. Marked as a pyart extension; `sys` is the maintained path.
- `today` (in `dates.py`): returns the current date. Official Arturo has
  `now` instead. Marked deprecated; `now` is the maintained path.

### Bugs fixed

- `evaluator.py`: `_get_path`/`_set_path` imported the non-existent module
  `arturo.builtins_collections`; any ticked path in-place operation (e.g.
  `'xs\0: 9`) raised `ImportError`. Now imports `arturo.builtins.collections`
  lazily. Regression test added.
- `timestamp` semantics did not match upstream (see above).

### Shared helpers

- `arturo/builtins/_paths.py` (new, pyart-internal): `path_of`, JSON
  round-trip helpers (`json_to_value`, `value_to_json`, `_from_python`,
  `_to_python`) previously private to `misc.py`. Mirrors the role of
  upstream `src/helpers/*.nim`. Not a library module; not registered.

### Registry bookkeeping

- `builtins/__init__.py`: install list updated (misc removed).
- `tools/inventory.py`, `tools/audit_upstream_library.py`: module lists
  updated.
- `docs/BUILTIN_STATUS.md`: regenerated.

_Stage 1 closed 2026-11-30. Verification below._

### Verification (Stage 1 close-out, 2026-11-30)

- `python3 tests/test_language.py` — **105/105 passed** (103 original checks + 2 new:
  `'d\a: 42` ticked in-place dictionary write, `'xs\0: 9` ticked in-place block write).
- `python3 tools/inventory.py` — **551 declared / 345 implemented / 206 stubs**
  (`module` deliberately moved to the stub column: upstream declares it arity-1
  returning a `Module`; the placeholder semantics were dropped rather than
  shipped as-is).
- `docs/BUILTIN_STATUS.md` — regenerated (`tools/inventory.py --markdown`).
- Benchmark: **338/338** reference-pass examples passed (100%); see the Stage 2
  verification section for the authoritative post-Stage-2 run.

---

## 2026-11-30 — Stage 2 (closed): REPL with auto-print and `console.art` parity

_Baseline: stage 1 closed; `tests/test_language.py` 105/105._

`python3 -m arturo` with no arguments previously entered a minimal stub that
required explicit `print`. This stage replaces it with a faithful port of the
official interactive console (`src/scripts/console.art`, pinned upstream
revision c39990de) — `arturo/repl.py` (new), wired into `arturo/cli.py`.

### What shipped

- Auto-print (`→ value :type`, gray, `:type` gated on `Repl\types?`),
  right-aligned timing per entry (`ms`/`s`, gated on `Repl\timings?`),
  results toggle (`Repl\results?: false` restores manual-print mode).
- `Repl` settings object (dictionary): `intro?`, `clearScreen?`,
  `completions?`, `hints?`, `results?`, `timings?`, `types?`,
  `inspect?`, `cleanStack?`, `promptColor`. Live changes are **persisted**
  to `~/.arturo/config.json` (key `repl`; `ARTURO_REPL_CONFIG` env var
  overrides the file path). Defaults and types mirror `console.art`.
- `~/.arturo/repl.art` startup script (run before first prompt; session
  values only, never persisted — upstream semantics).
- `~/.arturo/history.lst` history (2000 entries, tty only).
- Multi-line entries: bracket/string-aware continuation (`.. ` prompt);
  unterminated strings/blocks are joined, matching upstream's behavior of
  never hard-erroring mid-entry.
- TAB completion over builtins + user symbols, with `name.attr` attribute
  completions (flag attributes → `name.attr `, value attributes →
  `name.attr: `) and documented candidate lists (one-line docs from
  `builtin_docs.json`) on repeated TAB — upstream's hints.
- Readline: editing, `UP` history, `Ctrl+R` search; `NO_COLOR` / `TERM=dumb`
  disable colors; unicode prompt (`❯ `/`→ `) with ASCII fallback (`$> `/`=> `);
  piped (non-tty) stdin evaluates entries line-by-line for scripting.
- `help` / `lookup "q"` inline documentation (name, signature, one-line
  description; `lookup :integer` filters by argument types, `.returns`
  honoured), ported from `console.art`, flat table rendering.
- Error rendering: `ArturoError`/parser errors render as
  `red-bold Kind: message`; unexpected evaluator exceptions are wrapped in
  `Script Error` instead of crashing the console.
- Header banner (`Arturo`, copyright, version/snapshot/arch, intro tips)
  ported from upstream layout; `clearScreen?`/`intro?` honoured; the
  version/snapshot line is built from the shared `sys_info()` extracted into
  `arturo/builtins/system.py` (upstream `sys` shares the same data).
- Non-implemented APIs are shown honestly: `Repl` is a plain dictionary
  (not `__replSettings`), JSON instead of `store.global`, startup-file
  semantics approximated (see PROGRESS.md Stage-2 entry for the full list).

### Fixes on the way

- Interpreter arity guard (`evaluator.py` call path and `ast.py` fast
  `_dispatch`): builtins called with too few arguments now raise
  `ArturoError("Value Error", "Not enough parameters …")` instead of
  `IndexError: list index out of range`. This is an interpreter-level
  robustness fix, not just a REPL cosmetic change.
- `keep_stack` parameter on `Interpreter.exec()` so the console can pop the
  value an entry pushed (upstream `unstack 1`) without paying for a global
  stack save/restore for scripts.
- `arturo/builtins/files.py`: pyart-extension dotted builtins (`read.json`,
  `write.json`, `parse.json`) got one-line docstrings so the `help`/`lookup`
  tables never render a blank description.
- `repl.py` runtime docs fallback: for builtins missing from
  `builtin_docs.json`, descriptions fall back to the Python docstring and
  parameters to arity placeholders (`a1, a2…`).
- `module` builtin: the old pyart placeholder (arity-0 path string) was
  removed; declared arity now matches official `Core.nim` (1, attribute
  `with`) and it raises `Not Implemented` until module objects are ported.
- `tests/test_language.py`: 103 → **105** checks (ticked in-place paths).

### Verification (Stage 2 close-out, 2026-11-30)

- `python3 tests/test_language.py` — **105/105 passed**.
- `python3 tools/inventory.py` — **551 declared / 345 implemented / 206 stubs**.
- `python3 -m compileall -q arturo tests tools` — passed.
- Benchmark re-run after the interpreter arity guard and the Stage 1/2 edits
  (independent re-run of `python3 benchmarks/run_examples.py --jobs 2 --timeout 60`):
  **338/338** reference-pass examples passed (100%).
- pty-driven interactive sessions verified: banner/colors, auto-print with
  timing, `Repl\intro?: false` persistence across launches (via
  `~/.arturo/config.json`), `~/.arturo/repl.art` timings suppression *not*
  persisted, multi-line `map 1..3 => [ … ]` continuation with `..` prompt,
  TAB candidate list with docs, error rendering for `1 +`, pipe-mode
  end-to-end (`echo '1 + 2' | python3 -m arturo`).

## 2026-11-30 (backfilled) — Initial port

Initial import of the Python port: tokenizer, parser, arity-driven AST builder,
tree-walking evaluator, value system and a large part of the standard library, ported
from the Arturo 0.10.1-dev sources (Nim). Includes the `python3 -m arturo` CLI, the
Rosetta/example benchmark harness (`benchmarks/`, scored against the examples the
**reference runtime itself passes**) and the documentation tools
(`tools/doc_examples.py`, `tools/cross_check.py`, `tools/inventory.py`).

Later stages — the per-module builtins split and REPL, the reflection-metadata
migration, `:environment`, the doc-page gates, the scope-frame (`unset`/`with`) fixes,
the census harness — each carry their own dated entries above and in
[`docs/PROGRESS.md`](PROGRESS.md).

---
