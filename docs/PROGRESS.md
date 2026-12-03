# Pyart implementation progress

_Last updated: 2026-12-02 (Unicode identifiers in `;;` doc comments; collections + iterators parity; `:bytecode`)_

## Scope

Port Arturo's `src/library/*.nim` at upstream revision
[`4e549e105c54af2e250381d578474b9064d9d4d2`](https://github.com/arturo-lang/arturo/tree/4e549e105c54af2e250381d578474b9064d9d4d2/src/library).
All library modules are in scope except `Ui.nim`. The dependency map, exact builtin inventory,
source imports and per-module Pyart coverage are in [`ARTURO_PORT_PLAN.md`](ARTURO_PORT_PLAN.md).

The target is semantic parity, not just a registered name: every source builtin must match its
arguments, attributes, return type, side effects, error behavior and examples. Source example
coverage is **not yet complete**.

## Stage 1 — syntax and runtime foundations (partial)

- Implemented Arturo's documented colon-form quantities (`2:s`, `1:ms`) while preserving
  rational notation (`1:2`), and wired `.times` into `do`.
- Implemented `pause` for integer milliseconds and time quantities, including common SI
  prefixes and upstream time-unit aliases.
- Core parser/evaluator behavior already covers arity-driven calls, attributes, `->`/`=>`,
  functions, control flow, paths and quantities well enough for the current reference corpus;
  known semantic edge cases remain and are listed in the audit/benchmarks.

## Stage 2 — reflection and function metadata (partial; do not treat as full-module completion)

- Read Arturo's `Reflection.nim`, `Core.nim`, `Types.nim`, `System.nim`, runtime helpers and
  function documentation at the pinned upstream revision.
- `arturo/builtin_docs.json` now has **396** source-extracted builtin metadata records from
  that exact revision. `tools/build_builtin_metadata.py` regenerates the snapshot offline from
  a source checkout. The local argument arities and accepted attribute names match all 396
  static declarations; generated aliases and non-static declarations still use local signature
  fallback, so metadata coverage is not 100% of the wider 551-name registry.
- `info`/`info.get` supports builtin records and user-function data comments/type annotations;
  method metadata lookup is available for user-defined objects. This does not imply that every
  Reflection builtin or every metadata field matches upstream in every case.
- This phase fixed `attr?` to observe without consuming an attribute, implemented `benchmark`
  (including `.get` returning elapsed milliseconds), and replaced the empty `stack` placeholder
  with a runtime value-stack view. `inspect` supports output, compact and indexed modes, but its
  formatting/color behavior still needs differential testing against Arturo.

## Stage 3 — source audit and module-by-module port (in progress)

- **Standard-library layout now mirrors the upstream `src/library/*.nim` files
  one-to-one.** Implementations that had accumulated in `core.py` (and a few
  in `strings.py`, `numbers.py`, `collections.py`, `iterators.py`) were moved
  into the official module files: arithmetic (`add`/`sub`/`mul`/`div`/`fdiv`/
  `mod`/`divmod`/`pow`/`inc`/`dec`/`neg` and their helpers) → `arithmetic.py`;
  bitwise ops → `bitwise.py`; `compare`/`equal?`/`less?`/… → `comparison.py`;
  `and?`/`or?`/… → `logic.py`; `throw`/`try`/`throws?` → `exceptions.py`;
  `print`/`prints`/`input` → `io.py`; `type`/`is?`/`to`/`define`/predicates →
  `types.py`; `union`/`intersection`/`difference`/`powerset`/`subset?`/… →
  `sets.py`; `average`/`median`/`variance`/`deviation`/`skewness`/`kurtosis` →
  `statistics.py`; `zip`/`unzip` → `files.py` (official archive semantics,
  `zipfile`-based, replacing the old block-pairing helpers); `sum`/`product` →
  `numbers.py`; `min`/`max`/`combine`/`couple`/`decouple` → `collections.py`
  (official locations); `split` → `collections.py`; `numeric?` → `strings.py`;
  `env`/`panic`/`path` → `system.py`; `abs`/`sign` → `numbers.py`; `dictionary`
  → `collections.py`. Shared aggregate helpers moved to
  `arturo/builtins/__init__.py`. Dead/shadowed implementations were deleted, not
  moved (`core.py` `array`/`max`/`loop`, `numbers.py` `scalar`,
  `collections.py` `copy`).
- **Every non-UI stdlib module now has a Python file** (`colors`, `databases`,
  `events`, `net`, `sockets`, `streams`, `tasks` are placeholders with upstream
  inventories; everything else carries real implementations). Audit is
  unchanged at **336/395** non-UI declarations implemented — the relocation was
  name-neutral. `tools/inventory.py --markdown` regenerated
  `docs/BUILTIN_STATUS.md`: **439 implemented / 117 stubs** out of 556 declared
  names (it previously did not import the quantity/crypto/new modules, so its
  old totals undercounted).
- `type?` was fixed to the upstream semantics (`type? x` — true when `x` is a
  `:type` value; it previously indexed a missing second argument).
- Verification after the move: per-module smoke tests (arithmetic, bitwise,
  comparison, logic, exceptions, types, collections, strings, numbers,
  statistics, sets, io, system, files incl. a zip/unzip round-trip); official
  `lib.arithmetic` — **2/2 passed**; `python3 tests/test_language.py` —
  **105/105**; full benchmark — **338/338**; official unittests — **12/43**
  (identical pass list to before the relocation); upstream audit regenerates
  `docs/ARTURO_PORT_PLAN.md`.

- Audited all **28** upstream module files: **395** declarations outside UI and **398** source
  example blocks. Pyart currently has registered implementations for **316/395** upstream
  declarations by name; this is a name-coverage measure, not proof of semantic parity.
- Reflection corrections covered in this update: `arity` includes local user functions;
  `symbols` returns bound values rather than placeholder nulls; `attr?`, `benchmark`, and
  `stack` have regression coverage.
- Started the host-system batch: `args` now follows the upstream key/value and positional
  block shape; synchronous `execute` modes, process information, process termination and
  the superuser predicate are implemented. `execute.async` still requires the not-yet-ported
  task runtime.
- Next implementation order follows dependencies: foundation and syntax/value contracts;
  pure value modules (`Colors`, missing `Crypto`/`Dates`/`Quantities`/`Sets` cases); then host
  integration (`Files`, `Io`, `System`, `Paths`); then databases, networking, streams, tasks
  and events. `Ui.nim` remains deferred by request.
- All **14 Reflection-module source example blocks** execute without errors in Pyart (smoke
  execution, not output differential). The full set of 398 non-UI source examples has **not**
  been executed or output-differential tested; this remains an explicit acceptance item.

## 2026-11-30 — per-module builtins split (requested stage 1) + interactive console (requested stage 2)

_Stage 1 (user-requested): stop cramming `builtins/misc.py`; map functions to the official
module placement one by one. Stage 2 (user-requested): REPL auto-print + parity with the
official `src/scripts/console.art` from the latest upstream master._

### Stage 1 — split `builtins/misc.py` into per-module files (closed 2026-11-30)

- Deleted `arturo/builtins/misc.py`. New module files mirror the official placement:
  `files.py` (`Files.nim`: read/write/copy/move/delete/exists?/file?/directory?/`timestamp`),
  `paths.py` (`Paths.nim`: absolute/absolute?/extract/list/relative),
  `system.py` (`System.nim`: arg/args/execute/exit/pause/process/script/superuser?/sys/`terminate`),
  `crypto.py` (`Crypto.nim`: digest/crc/encode/decode),
  `reflection.py` (`Reflection.nim` set incl. metadata helpers),
  `dates.py` gains `now`/`leap?`/`today?` (`Dates.nim`), `core.py` gains `module`/`import`/`export`
  (`Core.nim`). See `docs/CHANGELOG.md` for the full mapping table.
- `timestamp` semantics fixed to upstream (file path → `created/accessed/modified` dictionary).
- `evaluator.py`: latent `ImportError` for ticked in-place paths (`'xs\0: 9`) fixed
  (lazy `builtins.collections` import). Regression tests added (105/105).
- Pyart extensions: `today` (use `now`); the old `system` extension was removed
  (shadowed user words named `system`, breaking upstream parity; use `sys`);
  `read.json`/`write.json`/`parse.json` convenience wrappers documented as extensions.
- `module` provenance decision: the old pyart placeholder (arity-0 path string) was removed;
  `module` is now declared with the official arity/attribute signature (`signatures.py`,
  Core.nim) and raises `Not Implemented` until module objects are ported. Silently returning
  the wrong value was rejected.
- Inventory after the split: **551 declared / 345 implemented / 206 stubs**;
  `docs/BUILTIN_STATUS.md` regenerated from `tools/inventory.py --markdown`.

### Stage 2 — `arturo/repl.py`: interactive console port (closed 2026-11-30)

Port of upstream `src/scripts/console.art` (pinned revision). No-argument
`python3 -m arturo` now starts this console.

- **Auto-print**: each entry shows `→ value :type` (gray; `:type` gated on `Repl\types?`),
  right-aligned per-entry timing in `ms`/`s` gated on `Repl\timings?`. Uses
  `Interpreter.exec(..., keep_stack=True)` + `unstack 1`-equivalent pop.
- **Settings object** `Repl` (dictionary, not yet an `__replSettings` object):
  `intro?`, `clearScreen?`, `completions?`, `hints?`, `results?`, `timings?`, `types?`
  (default `true`); `inspect?`, `cleanStack?` (default `false`); `promptColor`
  (default `#orange`). Changes apply live and **persist** to `~/.arturo/config.json`
  (`repl` key; `ARTURO_REPL_CONFIG` overrides the path). Unknown keys/values rejected,
  TOML-ish upstream semantics approximated with JSON (store.global not ported).
- **Startup file** `~/.arturo/repl.art` (session values, not persisted), **history**
  `~/.arturo/history.lst` (2000 lines) — both honoured only for tty sessions.
- **Multi-line input**: bracket/string continuation detection + `.. ` prompt;
  unterminated-string entries join lines instead of erroring.
- **TAB completion** for builtins and user symbols; `name.attr` attribute completions
  (flag attrs → `name.attr `, value attrs → `name.attr: `); candidate list on repeated
  TAB with one-line docs (hints), like upstream.
- **Readline integration**: editing, UP/history, Ctrl+R search; `NO_COLOR`/`TERM=dumb`
  disables colors; non-tty stdin works for scripted use (banner printed, entries
  evaluated line by line, `exit`/EOF quits).
- **`help`** (flat table of implemented builtins, upstream truncated format) and
  **`lookup "what"`** (name/description/parameter-type search; `lookup :integer` filters
  by argument/return types via `.returns`) — terminal-only, as upstream.
- **Errors**: ArturoError/ParseError and unexpected evaluator exceptions render as
  `red-bold kind: message` (e.g. `Value Error: Not enough parameters`); previously a
  short call could crash the console with a raw traceback (interpreter now also guards
  builtin arity: missing args raise `Value Error` before the body runs).
- **`sys` info**: extracted `sys_info()` in `arturo/builtins/system.py`; header banner
  (version/snapshot/arch, copyright line) mirrors upstream console layout.
- Verified by pty-driven sessions (banner, auto-print, `x: 42` → `→ 42`, multi-line
  `map … => [ … ]`, `Repl\intro?: false` persistence across launches, `repl.art`
  timings suppression without persistence, history file written on exit, TAB candidate
  list with docs, error rendering). Interactive-only behaviors (Ctrl+R search) are
  readline-provided.

Explicitly not ported yet (next stages): upstream `lookup .returns` edge semantics,
startup trace tricks in `console.art`, `Repl` as a true `__replSettings` object with
`attr?` semantics, and the official-test-runner milestone (Stage 3, untouched).

## 2026-11-30 — differential parity census vs the reference binary

A standing differential-testing harness (`tools/cross_check.py`) replays every
documentation example extracted from the upstream sources against both pyart and
the reference Arturo binary (`/tmp/arturo-skill/bin/arturo`, `--no-color`) and
classifies the outputs (`identical` / `MISMATCH` / `MISSING` / `EXTRA` /
both-error / timeouts). Census size: **802 cases**.

Harness fixes made this round:

- Cases are now invoked with a **relative** script path, matching how upstream's
  own examples are written — `absolute` in upstream is
  `normalizedPath(joinPath(cwd, joinPath(folder, x)))`, which double-counts when
  argv is an absolute path (upstream's own `Paths.nim` quirk; a harness
  artifact, not a language-behavior question).
- `normalize()` now also absorbs variable-width hex heap addresses (already),
  wall-clock timestamps (ISO-8601) and the `nanosecond`/`timestamp` digits of
  `inspect` output — two processes never agree on those; format parity is still
  enforced.

Bugs found by the census and fixed (all gates green afterwards):

- **`info` rendering** — byte-identical to the reference binary (the only
  remaining difference is the heap address in the function-name line). Ported
  upstream's `getShortData` (word-middle split at 50 chars, max two lines) and
  `wrapLines` into `arturo/reflection.py`; usage-argument wrapping uses the
  upstream math (`limit = 80-11-4-len(head)`, continuation indent
  `len(head)+1`); the *options* column pads to the visible `maxLen` with
  continuation at `maxLen-3`; descriptions/returns use the word-middle split.
- **builtin metadata extraction** — `tools/build_builtin_metadata.py` `parse_attrs`
  now takes the first balanced `{...}` after `attrs =` (it previously missed
  tables guarded by `when defined(PARSERS):`, e.g. `read`). Regenerated
  `builtin_docs.json`: **408 records**; the only content change is `read`
  gaining its 17 `PARSERS`-gated attributes.
- **`encode.url`** — rewritten byte-wise to match upstream `helpers/url.nim`
  (unreserved kept; space → `+`, or `%20` with `.spaces`; `/` kept unless
  `.slashes`; everything else `%XX` uppercase). Verified identical.
- **Objects vs `define`** — methods are no longer copied into the object's
  member table (they live on the library-registered prototype; member lookup
  falls back to the spec), and member iteration order now follows the `define`
  field order (user-provided keys follow). `define` + `init` constructor output
  is byte-identical to the reference binary, including `inspect`.
- **`script` builtin** — implemented upstream's `getScriptInfo()`: the root
  block's `;;` lines are captured raw (indentation preserved; every line's line
  terminator is doubled, mirroring upstream's script-string builder byte for
  byte), then re-parsed by Arturo's own parser into a dictionary
  (`parseDataBlock`: label → dictionary, multi-value → block). `inspect script`
  is byte-identical to the reference binary.
- **`discard`** — was a stub raising "Not Implemented"; now evaluates its
  argument and pushes nothing (upstream `Core\discard`). Fixes `throws?` +
  `to :integer` validity probes (`validInteger?` prints `true`).
- **Destructuring (`let`)** — rewritten to upstream's `Core\let` algorithm,
  including the single slice-block rule (`[a [b] d c]: [1 2 3 4 5]`), all
  upstream error cases ("Missing values to unpack",
  "Missing assign variables to unpack", "Can't unpack multiple slices.",
  "Unpacking slice supports only one assignment", "Can't assign unknown type.")
  and Word-only scalar assignment to a block target.
- **`list`** — now keeps the literal path prefix (`./case.art` instead of
  `case.art`), sorts entries, and gains the upstream `.relative` attribute.
- **`relative` / `absolute`** — faithful upstream port:
  `relative` = `joinPath(currentFrame().folder, x)` (the folder *as passed*);
  `absolute` = `normalizedPath(joinPath(cwd, joinPath(folder, x)))` — including
  upstream's absolute-argv double-count quirk, reproduced deliberately for
  byte-parity; both are byte-identical to the reference binary for relative and
  absolute invocations.
- **`extract`** — the URL branch and the Color branch now exist: URL detection
  mirrors upstream's regex (`localhost:` or http(s)-host pattern), URL component
  extraction mirrors Nim's `parseUri` (scheme/host/port/user/password/path/
  query/anchor; case preserved; port as string; empty components present), and
  color extraction supports red/green/blue/alpha/hsl/hsv/hue/saturation/
  luminosity exactly as documented, including `extract url` dictionary output.
- **Multi-line (`{...}`) strings** — apply the final `unicode.strip` that
  upstream applies after `dedent` (trims trailing whitespace of the last content
  line); `inspect script` is now fully byte-identical.
- **1-ulp and identity notes:** `gamma` (binary routes through MPFR) and
  `skewness` differ by one ulp and are accepted as such.

Census results after these fixes (`tools/cross_check.py --from-docs`,
`mismatch7.json`):

- **identical: 551** of 802 (up from 539 before this round), both-error 66,
  MISSING 139 (pyart errors where the binary succeeds — the next work pool),
  EXTRA 15, ref-timeout 17, port-timeout 3, both-timeout 3.
- Remaining **MISMATCH: 8** — `gamma#0` / `skewness#0` (1-ulp floats),
  `process#0` (per-process id; pyart reports real memory, binary reports 0),
  `sys#0` (pyart's own identity: version/codename/`binary`/`release`, and no
  GMP/MPFR in `deps`), `symbols#0` (pyart lists a **superset** — 34 extra
  extension symbols — in insertion order rather than upstream's hash order; no
  missing or incorrect values; hash order is not byte-comparable), `sample#0` /
  `shuffle#1` (RNG; flickers between runs), `set#2` (`` `x` `` is a `:unit`
  literal upstream; the binary writes `chr(1)` into a string index, contradicting
  upstream's own documented example (`xello`) — pyart deliberately keeps the
  documented behavior).

Not a mismatch but worth noting: the reference binary's `symbols` output is
deterministic per build but neither insertion nor sorted order; pyart does not
reproduce it.

## 2026-12-01 differential-census follow-up (this session)

Gates re-verified **after** today's fixes (all green):

- `python3 tests/test_language.py` — **105/105 passed**.
- `python3 -m arturo /tmp/arturo-skill/tests/verify-rules.art` — **39/39 rules passed**.
- `python3 -m arturo /tmp/arturo-skill/tests/smoke.art` — output byte-identical to
  `/tmp/arturo-skill/tests/expected-smoke.txt`.
- `python3 benchmarks/run_examples.py --jobs 4 --timeout 60` — **338/338 passed (100%)**,
  44 examples beyond the reference runtime. (One transient regression this round —
  `rosetta/catamorphism.art` (`fold [1 2 3 4] => add`) — was fixed by correcting the
  seed-less fold default, re-verified 338/338.)

Fixes landed, each checked against the reference binary:

- **Complex arithmetic completeness** (`builtins/numbers.py`): module-level `_sqrt`/`_log`
  helpers were shadowed by the same-named builtins, so every complex trig/hyperbolic call
  crashed with a traceback (this was the whole "complex-math MISSING" census class). Helpers
  renamed `_csqrt`/`_clog`; `sqrt` handles complex (and negative-real → `nan`); `ln` is a
  dedicated implementation (complex/quantity; `x == 0` → `-inf`; `x < 0` → `nan`) matching the
  binary byte-for-byte on `ln 1.0` / `ln 0` / `ln neg 7.0`; `log` handles complex arguments and
  `ValueError` → `nan`; `exp` handles complex (`cmath.exp`). Complex outputs agree with the
  binary to ~1 ulp (documented class).
- **Regex engine** (`values.py`): Arturo regexes are PCRE-flavored but pyart compiled them with
  Python's `re`; `(?<name>…)` named groups failed silently (`compiled = None`) and crashed
  `match.capture.named`. `V.Regex` now translates PCRE→Python (`(?<n>…)` / `(?'n'…)` → `(?P<n>…)`,
  `\k<n>` → `(?P=n)`, atomic groups `(?>…)` → `(?:…)`, possessive quantifiers → greedy).
  `match` `.in:` window no longer crashes on raw `Range` bounds. `match.capture.named` now
  byte-identical to the binary; the `named` attribute was also being *popped* once per match
  (values printed as blocks instead of dictionaries from the second match on) — hoisted out of
  the loop.
- **Multi-parameter iterators over ranges/collections** (`builtins/iterators.py`):
  `map 1..6 [x y] …` etc. previously left `y` unbound (`Name Error: Identifier not found: y`).
  New `ChunkSeq` lazily groups any sequence into blocks of *k* for `nparams ≥ 2` (ranges stay
  lazy, trailing partial groups dropped, matching upstream `loopStep` semantics — verified
  against `iterateRangeWithParams` in the upstream source).
- **`.with:'i` index parameter** now works for `chunk`, `cluster`, `gather`, `fold`,
  `every?`/`some?` and the (rewritten) `enumerate` (upstream semantics: *count* items
  satisfying the condition, with optional index — pyart's old chunk-returning implementation
  was wrong and is replaced).
- **`chunk`/`cluster` semantics corrected** (`builtins/iterators.py`): `chunk` groups
  *consecutive* runs (documented upstream: "chunk together **consecutive** items");
  `cluster` groups *globally* in first-seen key order; both flatten multi-parameter pairs
  into each bucket (upstream `captured` is a `ValueArray`) and support `.value`
  (`[[key [items]] …]`). Both now byte-identical to the binary, incl.
  `cluster.with:'i … even? i` and `chunk [1 7 5 4 3 6 8 2] [x y] -> even? x+y`.
- **`fold` rewritten to upstream semantics** (`Iterators.nim` fold):
  seed-less default is derived from the **first element's** kind (Char/String → `""`,
  Floating → `0.0`, Block → `[]`, else `0`), the accumulator starts at that default and
  iteration begins at the **first** element (pyart previously skipped it). `fold.right`
  iterates the collection in reverse **with the accumulator as the trailing parameter**
  (`fold.right 1..3 [x y] -> x - y` ⇒ `2`, and the upstream string fold example gives
  `(1+(2+(3+(4+(5+0)))))` byte-identically). `fold.right` on infinite ranges now fails with
  Operation Error instead of hanging. `fold.with:'i` prints/computes `i * x+y ⇒ 188`,
  matching the binary exactly.
- **Literal in-place mutation** (`builtins/sets.py`, `builtins/bitwise.py`,
  `builtins/iterators.py`): `union 'a b`, `intersection 'a b`, `difference 'a b`,
  `map 'arr 'x -> …`, `select 'arr …`, `filter 'arr …`, `shl 'a 3`, `shr 'a 3` now resolve
  the literal to (getter, setter), compute, and store the result back — matching the binary
  byte-for-byte (`shl 'a 3` ⇒ `a: 16`, `map 'arr 'x -> 2*x` ⇒ `[2 4 6 8 10]`).
- **Regex `.capture.named` + attr-pop fix**: `attr_true` pops the attribute stack on every
  call; inside match loops this made later iterations lose the flag. Hoisted.
- Housekeeping: two stray benchmark-output artifacts moved out of the repository tree
  (`/tmp/stray-artifact-*.txt`); benchmark artifacts must not be committed.

Not yet re-verified against the binary after these fixes: the full 802-case census rerun
(`mismatch7.json` still reflects the pre-fix state). The census harness
(`tools/cross_check.py`) should be re-run and the numbers updated.

Census at the start of this round: 551 identical, MISMATCH 8, MISSING 139
(67 "Not Implemented" stubs + 72 other errors), EXTRA 15. Expected to improve substantially
after this round; the remaining known-hard items:

- **`:iterator` values** — *not an upstream feature*: `git grep` over the whole upstream
  tree (rev 179, master `b67edc9`) finds no `:iterator` type, no `iterator?` semantics and no
  lazy stream value. The reference binary `0.10.1-dev+43` does have one (`to :iterator`,
  `next`/`peek`, `.iterator` on the iterators), as a **scifx/Arturo-Future extension**.
  pyart therefore treats it as an optional extension, not as porting debt; the doc examples
  that implied otherwise were removed.
- **File operations silently succeed on failure** upstream (Files.nim swallows `OSError`;
  the binary exits 0 writing nothing); pyart raises `File Error`. Fix planned.
- **`panic.code:0`** — upstream formats a banner + exits 0; pyart exits 1 and ignores
  `.code:`/`.unstyled`.
- **`path` builtin arity** — upstream is arity-0 (`path` → getPathInfo dictionary);
  pyart has an arity-1 extension diverging from upstream.
- **`unique.id`**, **`product.cartesian`**,
  **`insert` into strings**, **date arithmetic**, **emit/on CtrlC**,
  **`import.https`**, and the 67 "Not Implemented" stubs (palette×5, channel×3, …).

## 2026-12-01 — doc-page gates, `constructor`, iterator parameter semantics, `sort.by` on objects

_Focus shift (user directive, 2026-12-01): first make pyart pass everything in the two
official doc pages (in-a-nutshell + Language reference), keep core/axioms first,
reflection (`info`/`inspect`/signatures) is the core. Iterators deprioritized as "core
primitives" but the compiled-loop path was blocking doc parity, so it was fixed._

Gates re-verified at the end of this round (all green unless marked otherwise):

- `python3 tests/test_language.py` — **105/105 passed**.
- `python3 benchmarks/run_examples.py` — **338/338** passed (100%), re-run after today's
  fixes (one transient regression caused by the `sort.by` object bug below — fixed and
  re-verified 338/338).
- `python3 tools/doc_examples.py nutshell` — rc=0, **16/16** must-contain strings present;
  1 line overridden (docs bug `=> [2*]`; upstream fails identically — verified against
  upstream source, `vm/ast.nim addThickArrowBlocks`).
- `python3 tools/doc_examples.py language` — **87/96 blocks execute clean, 0 failed**;
  9 overridden with recorded reasons: blocks 28/29 (page-order artifact: `user` used
  before definition), 41 (`store` NI), 42 (docs bug: `to :person ["John" "Doe"]!` passes
  2 positional args to a 1-field initializer; upstream's `objects.nim checkArguments`
  rejects this identically), 48 (docs bug: `string` method reads `\name` which is not a
  member of `:car`), 55 (`open.sqlite` NI), 56 (`listen` NI), 58 (`to :bytecode` NI),
  73 (signature illustration, not runnable source). Blocks 67/70 carry `expect_error`
  overrides (both are documented-failure examples in the page). `must_contain` is empty
  for this page — execution is verified, output is not yet asserted.
- The doc harness (`tools/doc_examples.py`) now executes the Language reference
  **cumulatively in page order** in one interpreter, stripping the page's REPL
  transcript markers (`> `) — fresh-interpreter-per-block testing produced spurious
  failures.

Fixes landed this round, each verified:

- **`constructor` builtin implemented** (`builtins/types.py`; upstream `Types.nim` +
  `helpers/objects.nim generatedConstructor`): generates an `init` method from a
  parameter list (`Word`/`Literal`/`String`/`Type` items; `\p: p` per non-Type item,
  e.g. `init: constructor [name :string]`), including an `ensure` type-check line like
  upstream's `newMethodFromDefinition`. Ungeneratable argument shapes raise a clear
  error (upstream silently discards them). Verified end-to-end:
  `define :person [init: constructor [name :string] sayHello: method [][...]]` +
  `to :person ["John"]!` prints `Hello John`.
- **Iterator parameters now shadow functions of the same name** — matching upstream's
  `evalIteratorBody`, which deletes `Function` symbols while the body translation is
  created. Two parts: (1) `builtins/iterators.py` builds the action block's compiled
  tree with clashing function symbols hidden (both their `user_arities` entries and
  their symbol values), restoring them afterwards; (2) the generic/generator path
  hides them for the whole protected region. Previously `select 1..10 'x [even? x]`
  after `x: $ => add` failed with `Name Error: Identifier not found: x` from the
  compiled fastloop path. Language doc blocks 86, 87, 91, 92 now pass; the closure-
  binding trigger (`x: $[x,y][add x y]` / `x: $ => [add & &]`) is fixed as a class.
- **`sort.by:'field` now works on objects** (`builtins/collections.py`): upstream's
  `sortedByKey` (helpers/arrays.nim) fetches the key from every item and sorts by
  `cmp` of the fetched values, for objects *and* dictionaries — pyart previously
  ignored `.by:` entirely whenever any element was an object (object-compare path).
  Found via `rosetta/kernighans large earthquake problem.art` (output was CostaRica
  instead of Krakatoa); fixed and re-verified 338/338, plus dictionary sorting still
  works.
- **`sortable` end-to-end verified** (`compare: sortable 'age` in a `define` block →
  generated `compare` method → `compare snowflake smith` ⇒ `-1`, `snowflake < smith` ⇒
  `true`, and `sort` orders objects by the field; all as the upstream example
  documents/implies).
- **Parser**: bare `\` + `:` now builds a `:pathlabel` (member-set path) instead of
  failing; fixes `case_45`.
- **Object ordering silently no-op-ed**: comparison/print hook call sites never passed
  `ev`, so object ordering silently fell back; `compare`/`ToStringM` now thread `ev`
  everywhere, and setting `print` on objects (ToStringM) works.

**The reference toolchain is now available again** (`scifx/arturo-language-skill` →
`/tmp/arturo-skill`, bundled `arturo 0.10.1-dev+43`; `scifx/arturo-bin` also cloned).
Gates re-verified with it:

- `verify-rules.art` — **39/39 rules passed**.
- `smoke.art` — output **byte-identical** to `tests/expected-smoke.txt`.
- 802-case differential census (`tools/cross_check.py --from-docs`, vs the bundled binary):
  **identical 589 / MISSING 106 / both-error 65 / MISMATCH 8 / EXTRA 15 / ref-timeout 16 /
  port-timeout 2 / both-timeout 1** (previous recording: 551 / 139 / 66 / 8 / 15 / 17 / 3 / 3).
  MISMATCH residue is all documented class: `gamma`/`skewness` 1-ulp, `symbols` (pyart lists an
  extension superset), `sys` (pyart identity), `process` (pid/memory), `sample`/`shuffle` (RNG),
  `set#2` (pyart keeps the documented behavior). The 16 ref-timeouts are hangs *of the reference
  binary itself* (`switch`/`and?` doc snippets, `while ø` by design, `pause`, `serve`, …);
  pyart errors out fast instead. `now#0` initially "mismatched" on wall-clock skew between the
  two processes — the normalizer now absorbs a sub-second `second:` skew as environmental.
- The two official doc pages were also compared **end-to-end byte-for-byte** against the
  reference binary (see below).

## 2026-12-01 (later) — end-to-end doc-page parity vs the reference binary

Both official pages now have **byte-identical output** to the reference binary:

- **in-a-nutshell**: full-file run, diffed — identical (the docs-bug line `map 1..10 => [2*]`
  removed on both sides; upstream *hangs forever* on it, pyart fails fast with a clean arity
  error — docs bug, confirmed by binary). Two real pyart bugs were found by this comparison
  and fixed: `loop 'a'..'c'` iterated integer codes instead of :char values (new `CharSeq`;
  char ranges now print as `'z'..'x'` too), and `type`/`is?` on custom objects returned
  `:object`/`false` instead of `:person`/`true` (`_type_name` now reads the prototype).
- **language.art**: cumulative page (81 runnable blocks, page order, REPL prompts stripped)
  diffed — 8 stdout lines, identical. Excluded: the 9 overridden blocks (see above), 67/70
  (documented-failure blocks; both confirmed to fail the same way in the binary — Type Error
  `append` / `Identifier not found: i`), and 86/87/91/92 (**the binary itself infinite-loops**
  when an iterator/arrow parameter shadows a user-defined function — e.g. `x: $ => add` followed
  by `print select 1..10 'x [even? x]` never returns; verified per line. pyart now compiles the
  iterator body with clashing function symbols hidden, mirroring upstream's `evalIteratorBody` —
  this was the fix for blocks 86/87/91/92 and the reason upstream cannot complete this page).
- Block 42 is a **docs bug**: `to :person ["John" "Doe"]!` passes 2 positional args to a
  1-field initializer (`:person` only has `name`); the binary rejects it with
  "Cannot initialize object of type: :person — Wrong number of parameters: 2, Expected: 1 name".
- Block 48 confirmed a docs bug ("as previously" second `define` wipes the initializer —
  binary errors with "Expected: 0" before the `\name`-member issue is even reached).
- Block 58 (`to :bytecode`) confirmed as **genuinely unimplemented in pyart** — the binary
  runs it fine (prints 1..10). Honest NI override stands.
- The nutshell skip-line override reason corrected: upstream *hangs* (not merely "arity error");
  pyart fails fast with `Value Error: Not enough parameters — Cannot perform: mul`.
- `execute.stream` now raises a clear Not Implemented instead of silently returning the whole
  output to be looped over character-by-character (it also made a real `ping` call).
- `log 0.0` now returns `-∞` (was `nan`), matching the binary; `now#0`-class wall-clock skew
  is absorbed by the census normalizer.

Still open / honest gaps (no parity claim): the `:iterator` lazy streams, task runtime
(`execute.async`/`serve`/`listen` — the sockets/HTTP cluster), `to :bytecode`, `store`,
117 `Not Implemented` stubs overall; `enumerate 1..10000000 => odd?` is a pyart performance
outlier (port-timeout); `input.repl` blocks on stdin in the harness (port-timeout);
file/IO error semantics vs upstream are not reconciled (upstream's Files.nim swallows OSError,
pyart raises File Error — direction deliberately unresolved pending a decision).

## 2026-12-01 (later still) — stage 10: `unset`, `with`, closure/print semantics

_Frame-undo (scope restore) semantics round._ Gates re-verified at the end of the round:
`tests/test_language.py` — **105/105**; `tools/doc_examples.py language` — **87/96**
(9 overridden, 0 failed); `benchmarks/run_examples.py --jobs 4 --timeout 60` — **338/338**
reference-pass examples (giving output like 39 further examples beyond the reference
runtime itself). All differential probes below were run against the bundled reference
binary (`/tmp/arturo-skill/bin/arturo 0.10.1-dev+43`).

- **`unset` fix** (`builtins/core.py`): a first touch of a symbol inside a function now
  records the slot in the innermost non-inline frame (`if ctx.frames and not
  ctx.inline_frames[-1]`, only if the frame does not already hold the name), after which
  `ctx.syms.pop(name, None)` runs — mirroring upstream `UnsetSym` (`recordScopeWrite` +
  `Syms.del`). Before this fix an unset inside a function leaked the deletion past the
  function's exit (no frame restore), contradicting both the upstream source and the
  binary in the stores case. Re-probed unset2–unset7 / scope1–7 / s11–s16: all match the
  reference binary.
- **`print` of a store-only block** (`builtins/core.py`, `_eval_collect`): store and
  `let` statements are no longer collected into block output — the same push rule as the
  VM (upstream `print` evaluates the block unscoped and pops everything down to the saved
  stack pointer; store leaves the stack untouched, user/control calls *do* leave their
  values there). A first cut of this fix also filtered user/control-call statements from
  the collection, which regressed the benchmark to **307/338** with truncated print lines
  (`Factorial of 1 =` — a user-call result was dropped). Narrowing the skip to stores
  only restored **338/338**. `with`-closures whose body is store-only now `print` as a
  bare newline, byte-identical to the binary (with2b/wp1–3).
- **`with` semantics** (`evaluator.py` root-kind; `builtins/core.py`): captured words are
  pre-stored in the ambient scope — pyart does **not** push a private captured frame.
  Upstream (`Core.nim` `with`) freezes the captured values as *constants* at `with`-call
  time (it calls `FetchSym(x.s)` at creation; a missing captured word errors there) and
  prepends `FetchSym`-as-constant + `Label` pairs to the body block, so every evaluation
  re-stores the frozen values. pyart keeps its ambient pre-store, which reproduces the
  same freeze. Verified byte-identical to the binary on with1–with15, withq/withq2,
  single1–4, with10 (fn-created with-var stays local; `print freshvar3` outside →
  Name Error on both runtimes), wp2 (mixed store + value body) — with the single accepted
  exception next.
  **Accepted divergence (documented, not replicated)**: the bundled binary
  (`0.10.1-dev+43`, semantics differ from its own source — see the `unset` notes and the
  parity census) fails to roll back the function frame for symbols recorded via unscoped
  closure evals: a top-level-created `with`-closure (store or pure body) evaluated inside
  a function leaves the captured/stored word (`outer`/`kit`) visible at top level after
  the function exits (probes `with4`, `with5`, `with15`). Adding *any* other store to the
  function (`q: 1` before or between the evals, e.g. `with13`/`withq`/`withq2`) flips the
  binary back to restoring; the flip is order-dependent and contradicts the rev43 source
  (`execFunction` replays the saved frame unconditionally). pyart rolls back correctly
  (`rebound`) in all of these. Decision (2026-12-01): keep the source-mandated semantics,
  document the binary's deviation; same class as the binary's unset-frame restore bug.
- **`using`**: no code change — read upstream `Core.nim` `using` (`prepareLeaklessOne("this")`
  + `SetSym("this", x, safe=true)` + `execUnscoped(y)` + `finalizeLeaklessOne()`) and verified
  parity on all probes: basic `this` injection (`using2`), nested `using` (`using4` — inner
  shadows outer, outer restored inside), `\path` vs `this\path` reads (`using6`), leakless
  restore after the block (`using7` — `this` afterwards errors as Name Error on both
  runtimes), dictionary objects. `with`'s companion `var`/paths were not in scope.
- **`FetchSym`** (rev43 `globals.nim`) is a plain symbol-table read that raises when the
  word does not exist — it is called at `with` *creation* time; the result is frozen into
  the block as a constant. pyart's freeze-at-creation matches (with6/with13, `y: outer`
  even after `x: "rebound"`).
- **W2 closed**: `x: "top"` + unset-only function called from a loop + `print x` ⇒ the
  reference binary errors with `Name Error: Identifier not found: x` (its unset-recording
  frames never restore — the established unset-restore bug; not a `loop`/`try` interaction).
  pyart prints `top`, matching the source semantics.
- `multi-arg `print`` evaluates right-to-left and only the first argument is printed on both
  runtimes — parity; noted so future output-comparison probes avoid multi-arg `print`.
- **Reference VM reading recorded for the `with` design decision** (rev43 @ `f956424df4`):
  `with` *mutates the body block in place* (inserts FetchSym/Label pairs at the front at
  creation time); `Label` tokens compile to `VariableStore` (`ast.nim`); `VariableStore`
  loads a constant and emits `opStore*` (`eval.nim`); blocks containing `Label` are excluded
  from inlining (`values/value.nim canBeInlined`). pyart does not implement block mutation
  or `Label` — the ambient pre-store is the chosen, source-compatible analogue.
- `docs/BUILTIN_STATUS.md` regenerated (`tools/inventory.py --markdown`): **536 declared /
  427 implemented / 109 stubs** — `unset`, `unstack`, `using`, `with` now report implemented;
  `clear`, `color`, `volume`, `request` implementations that had landed earlier were missing
  from the stale doc and are now listed.
- Stage-10 (this round) plus the `_unset` and `with`/`print` fixes were reviewed as one
  unit and gates re-verified after *each* change; probes live in `/tmp`
  (`unset*.art`, `scope*.art`, `with2b…with15.art`, `withq*.art`, `single1–4.art`,
  `using*.art`, `wp1–3.art`).

## Verification

- `python3 tests/test_language.py` — **105/105 passed**.
- `python3 -m compileall -q arturo tests tools` — passed.
- `python3 tools/inventory.py --markdown` — **427 implemented / 109 stubs** out of 536 declared names (`docs/BUILTIN_STATUS.md`, regenerated 2026-12-01).
- Full benchmark after this update, `python3 benchmarks/run_examples.py --jobs 4 --timeout 60`
  — **338/338 reference-pass examples passed (100%)** (re-verified 2026-12-01 after the stage-10 scope-semantics fixes; 39 further examples are beyond the reference runtime itself).
- Differential documentation-example census, `python3 tools/cross_check.py --from-docs`
  — **668/775 identical** (2026-12-01, re-run after stage 10); see the stage-10 follow-up section below.
- `python3 -m pytest tests -q` is unavailable because pytest is not installed; the repository's
  direct test runner is used.

## 2026-12-01 (verify follow-up) — census harness repair + post-stage-10 census

The census harness broke silently with the inline-metadata refactor: `docs_cases()`
enumerated `arturo.builtins.REGISTRY` without importing/installing the builtin modules,
and the empty registry made the tool print `no cases selected` — the recorded 589/802
predates the `builtin_docs.json` deletion, and nobody noticed the breakage until now.

- `tools/cross_check.py` fixed: `docs_cases()` now installs every builtin into a throwaway
  `Library` and reads the `@pymeta` `example` metadata off the registered functions (777
  cases enumerated; 775 run after the `benchmark`-example filter). The heap-address noise
  normalizer now also covers `address:0x…` (no separating space).
- **Census after stage 10 (2026-12-01, `--jobs 4`)**: identical **668** · both-error 40 ·
  MISSING 31 · MISMATCH 8 · EXTRA 11 · ref-timeout 14 · port-timeout 1 · both-timeout 2.
  The old 802-case universe shrank with the inline migration (**802 → 777 enumerated**),
  so the identical rate is not directly comparable with 589/802.
- MISMATCH list after the normalizer fix: `gamma#0`, `skewness#0` (1 ulp), `symbols#0`
  (documented superset), `sys#0`, `process#0` (identity), `shuffle#1` (RNG), `set#2`
  (documented port behaviour), `info#2` (the reference embeds the Nim declaration-site
  fields `line:`/`source:` in `info.get` output; the port omits them deliberately).
- `info#2` root-caused: the inline official docs no longer carry `line`/`source`, so the
  port cannot print them without pinning Nim source coordinates — recorded as an accepted
  divergence rather than re-implemented.
- Nutshell + language doc pages re-verified green after stage 10: nutshell rc=0 16/16;
  language 87/96 (0 failed) — see `doc_examples.py all` output.

## 2026-12-02 — pipe + labelled-attribute binding fix

`arturo/ast.py` `_add_attribute()`: on a **piped call**, a labelled attribute
(`.attr:value`) had its value bound as a positional argument while the attribute
stayed unset (silently wrong output; reported upstream in `scifx/Temp` `pyart-上游bug`,
fix provided by the reporter as `0001-pipe-attribute-label.patch`). The pipe branch
returned `pipe_parent` unconditionally; it now returns the attribute node when
`is_label` (mirroring the non-pipe path), so `_roll()` can absorb the following value.

Verified against the reference binary (`/tmp/arturo-skill/bin/arturo 0.10.1-dev+43`):
`/tmp/blender_bug/repro.art` — all 3 cases print
`b = [1 2 3] | .x = 99 | .y = ...` identically to the reference (previously cases 2–3
printed `b = 99` with null attributes); `repro_registered.py` —
`paint: b=[0.95 0.78 0.26] | .m=1.0 | .r=0.18`. Edge cases re-checked byte-for-byte:
bare boolean switch attr in a pipe (`"A" | f.flag [1 2 3]` → `.flag = true`),
flag+labelled mix (`.flag.x:42`), arithmetic as an attribute value (`.x: 1 + 2` → 3),
newline-separated pipe target, and trailing label (`"A" | f.x:` — both runtimes
raise `Value Error: Not enough parameters`, identical behavior modulo formatting).
Six regression cases were added to `tests/test_language.py` (**111/111**).

Gates re-run after the fix: `tests/test_language.py` — **111/111**;
`tools/doc_examples.py nutshell` — rc=0 **16/16**;
`tools/doc_examples.py language` — **87/96** (9 overridden, 0 failed);
`benchmarks/run_examples.py --jobs 4 --timeout 60` — **338/338** (a re-run at the
default 20 s timeout under parallel load timed out 4 heavy Rosetta examples
(`abundant odd numbers`, `ascending primes`, `circular primes`,
`permutations - derangements`); all 4 match their `.res` byte-for-byte when run
standalone and none uses labelled attributes, so this is load, not a regression).

## 2026-12-02 (later) — `inc`/`dec` on a ticked symbol: fused into compiled loops

User-reported: the 10M-iteration benchmark `loop 0..10000000 'x [inc 'a]` took
~14–20 s (vs ~4 s equivalent Python). cProfile showed 22M Python calls per 1M
iterations, dominated by the generic call chain for `inc 'a` (dispatch + inplace
closures + `_add_values` + `to_number` x2 + `V.Integer(1)` per call).

- `arturo/ast.py` — `_Compiler.try_incdec_store()`: `inc|dec 'a` (single ticked
  symbol) compiles to fused read → int add → `ctx.set` → box; generic call remains
  the fallback for everything else (non-integer, missing symbol, path literal,
  hoisted context). `ctx.set` keeps the frame-undo record, so in-function scope
  semantics are unchanged. `_pure()` no longer treats in-place `inc|dec 'a` as pure.
- `arturo/builtins/__init__.py` — `inplace()` literal case: one closure, direct
  `ctx.get` (was two lambdas + tuple plumbing via `ev.inplace_target`).
- `arturo/builtins/arithmetic.py` — shared `_ONE` constant instead of per-call
  `V.Integer(1)` allocation.

Benchmark (this machine): 10M iterations ~20.4 s → **~5.5 s** (~3.7x); cProfile
22M → 4.1M calls per 1M iterations. Correctness spot-checked against the
reference binary (float accumulator, `dec`, in-function `while` scoping, `if`
guard, `b: inc 'a`, `until [inc 'a] [cond]`; loop parameter does not leak, as
upstream). Not done on purpose: skipping the per-iteration `syms[param]` binding
for bodies that don't mention the parameter (an `do "…"` in the body could
read it — divergence risk outweighs the ~0.5 s gain).

Gates re-run: `tests/test_language.py` — **111/111**; `doc_examples nutshell` —
**16/16**; `doc_examples language` — **87/96** (9 overridden, 0 failed);
`benchmarks/run_examples.py --jobs 4 --timeout 60` — **338/338**.

## 2026-12-02 (verify) — the seven light modules re-proved by value

`Arithmetic Bitwise Crypto Logic Numbers Strings Dates` were re-checked against
the upstream `info` examples rather than their registration: **306/422**
documented values assert, 76 are pinned to `docs/UPSTREAM_BUGS.md` §7, 40 are
notation, 0 errored. Two harness bugs had been hiding work (zero-assertion
builtins, `; =>` steps) and a third had been hiding a waiver (duplicate
`DOC_DEFECTS` keys); the tool now fails on a silent builtin and reports
coverage per builtin (**126 of 134**, 8 waived by name). The date dictionary
was aligned key-for-key with `newDate`, dropping a fork-only `timestamp` and
fixing `Day`/`Month`/`nanosecond`/`utc`. Gates: `example_assertions`
306/422 · `datearith_parity` 15/15 · `module_examples` 239/239 ·
`signature_audit` 134/134 · `attrs_audit` clean · `test_language` 163/163.

## Remaining acceptance work

1. Implement all non-UI declarations to source behavior; prioritize undercovered host/system
   functions and remaining Reflection/Types/Quantities/Colors/Crypto functions.
2. Build a controlled source-example runner and execute/diff all 398 non-UI source examples
   against the same Arturo revision. Isolate filesystem/process/network effects; document only
   true platform-dependent skips.
3. Keep the full Rosetta/example benchmark passing after each semantic batch; report exact
   failures instead of equating language tests with benchmark coverage.
