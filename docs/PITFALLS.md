# Pyart pitfalls — known traps, as of the decorator/reflection stage

This file catalogues the traps we know about **right now**. Per the working
agreement for this stage, these are *recorded*, not fixed: fixes wait until
the overall code is elegant again. When you fix one, move the entry to
"Fixed" at the bottom and say how it was verified.

Entry format: **[AREA]** what breaks · why · how to recognise it · what is known.

"Reference-verified" below always means: checked against the reference Arturo
binary (`/tmp/arturo-skill/bin/arturo`, `0.10.1-dev`), not against the port.

---

## 1. Pyart-only extension words have no reference oracle

These words exist only in pyart; any claim about their correctness is
*port-constructed*, not parity-checked:

| word(s) | file | note |
| --- | --- | --- |
| `newline` | `builtins/core.py` | prints nothing, pushes nothing; reference: identifier not found |
| `if?` / `unless?` / `when?` / `else` (0.9 syntax family) | `builtins/core.py` | reference does not know them (identifiers not found) |
| `hasKey?` `key?` `distinct` `total` `clip` `dump` | `builtins/collections.py` | reference rejects/interprets differently; port semantics chosen by analogy |
| `none?` | `builtins/logic.py` | permissive extra accepted by the port, rejected by the reference |
| `today` | `builtins/dates.py` | deprecated pyart extra; use `now` |
| `system` | `builtins/system.py` | returns `[os arch]`; use upstream `sys` |
| `speed?` and the quantity predicates | `builtins/quantities.py` | generated from a formula table; pyart-only |
| `read.json` / `write.json` / `parse.json` | `builtins/files.py` | upstream JSON goes through `read .json` / `write .json` attribute syntax |

Specific unverified spots inside that family:

- **`unless? 0`**: the port's `is_truthy` treats `0` as truthy (it mirrors the
  VM check `not (kind == Null or isFalse(x))`), so the block does **not** run.
  There is no reference binary to check this against; do not "fix" it based on
  Python intuitions about falsiness.
- **`when?` semantics** are port-invented (returns a logical: whether any
  `cond action` pair matched). A malformed pairing or `when?` with an empty
  block has never been differential-tested. The only differential evidence we
  have is that an invalid probe (`when? [x] ...`) produces the same error
  message on both runtimes — not evidence of semantic parity.
- **`hasKey?`/`key?` on `:environment`**: `_has_key_values` treats environment
  values as dictionary-like (`values.py` `Environment`, a live view over
  `os.environ` since 2026-12-01). `hasKey?` itself is a pyart extension with
  no upstream counterpart, so this leniency has no oracle — it is internally
  consistent and reference-verified only for `key?`.

## 2. `info.get` / reflection honesty gaps

- **Declared∩docs intersection is implemented but narrow** (`reflection.py::_attribute_specs`):
  words whose attribute handling happens inside the evaluator or inside the
  callee (i.e. most upstream `@impl` ports) declare no attrs, so the port still
  shows the **full upstream docs superset** for them. Auditing the real
  implemented set per word is an upstream-source task — do it word by word.
- **`info.get 'read` advertises attrs the implementation does not honour**
  (docs list `stream`/`buffer`). The fix direction (show only what is
  declared) is implemented in `_attribute_specs`, but whether that output is
  accepted is **pending user confirmation** — do not treat the current text
  as settle behaviour.
- **`arity` (registered-function reflection)**: `info.get` on a plain Arturo
  `function` now shows `x:[:any]` (from its doc record) and `returns:[:nothing]`
  — this was verified **byte-identical to the reference** on a probe
  (`;; adds two numbers` / `f: function [x y][x + y]`), not assumed.
- **`address:`** is Python `id()` — not a stable identity anywhere, and not
  comparable across processes. Cosmetic; keep format parity, drop meaning.
- **`example:`** for `@impl` words without `_arturo_meta` shows the upstream
  docs examples, which may exercise unimplemented attributes.

## 3. Marshal / conversion contract (`arturo/marshal.py`)

- **Bare `None` return ⇒ `void` (nothing pushed)** — changed this stage and
  gate-validated. Only `Optional[...]`/`Union[..., None]` annotations map a
  Python `None` to Arturo `null`. If you write `-> None` expecting `null`,
  you get silence instead. Do not revert this; several words depend on it
  (`print newline` was the original failure: "Not enough parameters — Cannot
  perform: print").
- **`Optional[...]` ⇒ `null`** is implemented (`_optional` handling in
  `from_value`) but not exercised by any in-tree pyword; changing it is not
  covered by the 105 checks.
- **`Union[a, b]` argument hints** degrade to "first non-None member wins"
  (`to_value`); true union coercion with validity checks was not attempted.
- **`list[T]` hints on a `:range` pull in `range_values`** — this path was
  broken until this stage and is now fixed (items materialise as
  `V.Integer` before coercion). Other iterable hints (`tuple`, `set`) are not
  supported.
- **`to_value` for dicts** produces plain `:dictionary` — there is no way to
  build an `:environment` or `:object` through marshal today.
- **`bytes` round-trips as `:binary`**, strings round-trip as `:string`, and
  `V.Char`/`:word`/`:label` all flatten to Python `str` — the distinction is
  lost in the return direction (Python `str` → `:string`, never `:char'`).

## 4. Decorator/registry mechanics

- **`@pyword` collects in a module-level pending list at import time**
  (`arturo/py.py::_PENDING`) and registers on `Interpreter()` construction /
  `register_pending`. Import order determines registration order; reloading a
  module (REPL `library.reload`? not implemented) re-registers silently.
- **Registration order bumps the library version per word**
  (`Library.register` increments `_version`); N pending words = N bumps.
  Harmless, but don't benchmark registration in a hot loop.
- **`@pymeta` bypasses arity checking** — it attaches metadata to a raw
  `(ev, args)` impl. A wrong `arity=` in `@builtin` is not caught by
  `@pymeta`; it is caught only by the parser at call sites that omit values.
- **`@pymeta` meta attrs are the registered attribute set** — every builtins
  registration declares its attrs inline now (including `attrs=[]`), so the
  registration-time declared set is exactly the inline declaration. A word
  with no inline `attrs=` registers no attributes.
- **Empty registration metadata shadows the docs fallback** — `pymeta` used
  to emit `example: []` unconditionally, which hid the upstream docs examples
  for factory words (e.g. `gamma`, `sin`). Fixed: empty examples fall back to
  the docs JSON. Same class of bug may exist for other falsy fields — check
  `user.get(...)` with an `or` before assuming fallback works.
- **`_resolve_hints`** — one bad annotation no longer poisons the whole
  signature (per-parameter fallback to `eval` in the function's module,
  strings kept as strings). Directly unit-tested? No — covered only by the
  fact that every `ev: "Evaluator"` pyword works. Add a test.
- **`_check_word_name`** rejects anything that does not round-trip through
  the lexer as one `:word` token. Consequence: no hyphenated or dotted
  @pyword names — dotted extension words (`read.json`) must live behind
  `@pymeta`, never `@pyword`.

## 5. Environment values — reference-verified (2026-12-01)

**权威记录：[PENDING_FIXES.md](PENDING_FIXES.md)「已修复」2026-12-01 ENV 条。**

- `values.py::Environment` is a **live view** over `os.environ`
  (`_EnvironView`), implementing upstream's `:environment` (probed against
  the reference binary 2026-12-01): missing keys yield `:null`;
  `env\X: v` writes through (children see it); `env\X: null` deletes the
  variable; `new env` yields a **detached** `:environment` snapshot.
- `extend` explicitly rejects `:environment` (upstream requires
  `:dictionary` for that argument; the port fails deterministically instead
  of silently writing into the process environment).
- **Plain-dictionary missing key keeps raising Key/Index Error** — this is
  deliberate and reference-aligned (upstream's `get` on a missing dictionary
  key raises too). Do not "helpfully" change it.
- `hasKey?` is a pyart extension (no upstream counterpart); it treats
  environment as dictionary-like. No oracle exists; the leniency is
  documented and consistent.
- Extension words (`distinct`/`total`/`clip` …) iterate environment as a
  dictionary — port-invented, no oracle.

## 6. Parser-visible superstitions

- **`->` captures only the next statement** — the parser has no
  newline/indent information, so multi-line arrow chains parse differently
  than upstream (README known deviations). Any `.art` you write for a probe
  must put arrow bodies on one line to be comparable at all.
- **`date - date` raises**; the reference returns a `:duration`.
- **`to :date` from a plain string**, variadic `min`/`max`, `distinct`,
  `none?`, `slice`/`drop` on ranges are permissively accepted by the port and
  rejected by the reference — the reference is the spec for these.
- **`.` after a word is the attribute operator** in both languages; a dotted
  word name is not one token. Never spell an extension word as
  `foo.bar` expecting a single identifier.

## 7. Reference-binary hazards (workflow)

- **`alias ""` hangs the reference** (>30 s). Do not probe it.
- **Out-of-bounds `insert` hangs the reference**. Do not probe it.
- The reference **writes nothing**, but the port sometimes does: example
  programs that `write` into CWD litter the repo (observed: `pyart_convert.txt`,
  a stray `[name:john …]` object dump under `benchmarks/examples/rosetta/`).
  Always `git status` before committing and purge strays.
- **Examples that `write` used to litter the repo**: a dictionary passed as a
  file argument was silently stringified into a bogus file name (e.g. a file
  literally named `[name:john ...]`). The port now enforces the upstream
  `:null | :string` constraint on `write`'s path itself (Type Error otherwise),
  so this class of stray is closed for `write` — but `write.binary`,
  `write.buffer` etc. are separate paths; keep the `git status` habit.
- Probe with **files, not `-e` strings** — the reference parses `-e` input
  differently than files; JSON probes through heredocs are quoting traps.
- Pipe through anything (`| tail`) and `$?`/`PIPESTATUS` disappears inside a
  subshell you don't control; capture `rc` explicitly.
- Benchmarks each spawn fresh interpreters; "338/338 now" does not prove an
  example is deterministic (RNG/`shuffle` class).

## 8. Known, catalogued, *not to be fixed in this stage*

- Library coverage: 427/536 declared names implemented (109 stubs); census
  668/775 byte-identical (census repaired 2026-12-01: enumerator now reads the inline
  @pymeta examples; 777 cases enumerated, 775 run);
  the census classes of accepted divergences
  (`gamma`/`skewness` 1 ulp, RNG words, `sys`/`process` identity, documented
  port supersets) — see README "Known deviations" and `tools/cross_check.py`.
- Interpreter speed: ~1.5–2 µs per loop iteration; heavy examples live at the
  20–50 s frontier with a 60 s timeout.
- `.async`/`.parallel` accepted, not executed concurrently.
- `inspect` returns the string, reference prints it.
- REPL TAB completion (`DECLARED_ARITY`) is not synced from `@pyword`
  registrations yet.
- Agent-shell example parity (`agent.art`, `ai.art`, `openai.art`, `ais.art`,
  `lib/rss.art`, `_proj_test.art`) is **exit-code parity only** — network/AI-
  bound at runtime, so no output parity claim is possible.

## 9. Fixed in this stage (for the record)

- **Inline reflection metadata for all 285 builtin registration sites**
  (`@pymeta`, docs-driven, hand-verified attrs) — no more shared-JSON
  dependence for implementation-bearing words; the `signatures.py` ATTRS
  table was deleted (stubs register no attributes). Inline declarations are
  also consulted first for `args` (the docs JSON serves stubs only).
- **Strict attribute exposure** — `_attribute_specs` no longer returns the
  docs superset; `pymeta(attrs=[])` hides everything.
- **`pymeta` empty-`example` shadowing** — factory words (gamma, sin) now
  inherit the docs examples.
- **Zero-arity words** — `info.get` shows `args:[]` (was a placeholder).
- **Dead `export` registration** in `core.py` (overwritten at install time by
  `modules.py`, referenced nowhere) removed.
- **@builtin(attrs=[...]) stripped** — call-site declaration removed where
  the inlined `@pymeta` is authoritative (one source of truth per word).
- **`write` / `write.json` accepted any file argument** (upstream constrains it
  to `:null | :string`): a dictionary path was stringified into a file created
  in CWD (observed twice). `write` now raises Type Error for non-string,
  non-null paths; `write.json` does the same and treats null/void/nothing as
  "return the JSON string" (previously silently wrote a file named after the
  object and returned `null`). The `rosetta/json.art` example now fails on
  both runtimes (reference: Type Error, rc=1, no file) instead of passing
  unverified.
- **`write.json` reflection metadata** lied (`returns:[:nothing]`, path typed
  `:string` only); it now reports `[":string", ":nothing"]` and accepts a
  union `[":null", ":string"]` for the path argument.

- **Marshal range expansion**: `from_value` fed Python `int`s into a path
  expecting Arturo values (`AttributeError: 'int' object has no attribute
  'kind'`); items are now materialised as `V.Integer`. Probe:
  `@pyword def f(items: list)` called with `1..5`.
- **Marshal return semantics**: bare `None` ⇒ `void` (was `null`); only
  `Optional`/`Union` ⇒ `null`. Fixed `print newline` and friends.
- **`key?` dangling reference**: `_has_key` was renamed away (now
  `@pyword hasKey?`), leaving `key?` calling a non-existent helper
  (`NameError: _has_key`) — 5 benchmark examples failed. New
  `_has_key_values()` is shared by `key?` and `hasKey?`. Gates re-run:
  105/105, doc_examples rc=0, benchmarks 338/338.
- **`info.get` on plain `function` values**: `args:[:[:nothing]]` →
  now `x:[:any]` (doc-record fallback added to `_signature_args`).
  Verified byte-identical to the reference probe.

## Verification ledger (state at the time this file was written)

_2026-12-02 update: after the pipe + labelled-attribute fix — test_language **111/111** · doc_examples rc=0 (16/16; language 87/96, 0 failed) · benchmarks **338/338** (`--jobs 4 --timeout 60`)._

- `tests/test_language.py` — 105/105
- `tools/doc_examples.py all` — nutshell rc=0 (16/16); language 87/96 blocks
  (9 overridden, 0 failed)
- `benchmarks/run_examples.py --jobs 4` — 338/338 (+38 ref-cannot-run)
- agent-shell smoke matrix — ref/port rc identical for all 19 probed files
- Reflection sweep — 554 registered words resolve without error; 85 expose
  attrs (all declared inline; every attr read anywhere in the builtins module
  graph — direct, helper-transitive, loop-constant, cross-module — was
  verified against its declaration on 2026-11-30; count re-verified at 85 on
  2026-12-01, supersedes the 103 noted at first migration); hidden lists
  spot-checked against adjudication
- Reflection probes — `if?`, `speed?`, `gamma`, `parse`, user `function` —
  compared against reference binary where the word exists upstream
