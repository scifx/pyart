# Pyart changelog

Work log for the port. Every stage lists what was done, why, and how it was
verified. Newest entries first.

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
