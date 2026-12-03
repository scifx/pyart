# Parity notes

## Verifying "parity": how these modules were re-checked

Registering every upstream builtin, or running each `info` example once, does
**not** prove parity: `alphabet` registered perfectly, ran without error, and
returned the wrong kind of value.  The re-review of `Arithmetic Bitwise Crypto
Logic Numbers Strings Dates` therefore uses two additional gates.

### `tools/signature_audit.py` - declared types

Compares every builtin's `args`/`returns` from `src/library/<Module>.nim`
against `param_types` / `doc.returns` of the live library.  Result: **134/134**
match.  The only deviations are `add`/`sub`, which accept and return `:date`
(the fork's date arithmetic the user asked for); they are allow-listed by name
and reason in the tool so a *new* divergence cannot hide behind them.

### `tools/example_assertions.py` - documented values

`tools/examples_check.py` asks "did the example run?".  This tool asks "did it
produce what the docs say?".  It understands the four conventions upstream
uses (trailing `print x   ; value`, a following `; value` block, `; => value`
echoes, and `$>` transcripts) plus in-place assertions (`add 'a 1   ; a: 5`).

Result on the seven modules: **306 matched, 76 explainable by catalogued
upstream documentation defects (§7), 40 are documentation notation rather than
values, 0 errored** (305/422 after §7aa was catalogued - `encode`'s own example
now counts as a defect rather than a pass, which is the honest reading).

`Collections` (46 builtins) reports **160/223 with 0 builtins affected and 0
errored**, and `Iterators` (15 builtins) **45/66, 0 affected, 0 errored**.

**126 of 134 builtins produce at least one assertion.**  The eight that do not
are all named, with a reason, in `UNASSERTABLE` inside the tool - and the tool
*fails* if that table ever stops matching, or if any builtin silently produces
nothing:

| Builtin | Why it cannot be asserted |
|---|---|
| `and?` | §6a - the documented block is closed twice (does not parse) |
| `nand?` `nor?` `xor?` `xnor?` | §6b - unterminated string literal (does not parse) |
| `angle` | §6c - `to complex` without the colon is not a type (does not parse) |
| `join` | §6d - the example is a `$>` REPL transcript |
| `random` | §6e - the documented value is prose, not a value |

Three harness bugs had to be fixed before those numbers meant anything; each
one had been *hiding* real builtins rather than failing loudly:

1. **Zero-assertion modules looked verified.**  `steps_for` dropped every
   `;` line whenever the expectation was not an inline trailing comment, so
   ten builtins (`and? or? not? outdent strip translate` …) produced no
   assertion at all.  The tool now prints the silent builtins and exits
   non-zero.
2. **A `code` line followed by a `; => value` line produced no step**, because
   the inline splitter claimed the `; => 0.5` as that line's own output.  The
   arrow line is now checked first (§7e's `sin` example).
3. **`DOC_DEFECTS` was a dict with duplicate keys.**  `acsech` was listed under
   §7d, §7c and §7a; Python keeps the last, so §7a's pinned value silently
   disappeared for a whole round.  It is now a list of `(builtin, kind)` pairs,
   and §7b/§7h/§7i/§7e waivers are *pinned* on both sides
   (`("pin", documented, actual)`), so a regression fails the gate instead of
   being absorbed by a blanket "documented value is simply wrong".

Clock-dependent examples are no longer skipped either: `ARTURO_PRETEND_NOW`
freezes (but keeps advancing) the one clock all of `now`/`past?`/`future?`/
`today?` read, so `now`, `after`, `before` and the weekday predicates each run
against the instant their own documentation implies.

### Defects this gate found (all fixed)

| Builtin | Was | Now |
|---|---|---|
| `encode.url` | `.slashes` ignored; `/` never escaped | `/` escaped by default, `.slashes` turns it off (Nim's `encodeSlashes=true`) |
| `digits` | block input ignored, returned the block | composes digits back into a number (`digits [1 2 3]` → `123`) |
| `reciprocal` | float input returned a `:floating` | float → rational first, so `reciprocal 3.2` → `5/16` |
| `join` | `returns` metadata lacked `:binary` | all-`Binary` block documented as returning `:binary` |
| `numeric?` | `float()` test: `"3:5"`, `"0xdeadbeef"` false | parses like upstream, so both are `true` |
| `replace` | block matches returned the input unchanged | positional / broadcast block replacement |
| `capitalize` | no in-place form, no `:char` | in-place + `:char`, only the first character changes |
| `unescape` | only `\\`, `\"`, `\xNN` decoded | full `strutils.unescape` table (`\n`, `\t`, …) |
| `prefix?` / `suffix?` | `:regex` argument always false | anchored regex / char / string dispatch |
| `pad` | in-place form never wrote back | rewrites the literal in all three modes |
| `atan2` | doc value differed from upstream's own source | corrected to `0.5880026035475675` |

### Date values found while re-auditing `Dates`

The date *dictionary* is the type's whole surface (`get`, `d\name`, `inspect`),
so it was checked against `newDate` (`src/vm/values/value.nim:552`) key by key:

| Was | Now |
|---|---|
| a twelfth `timestamp` key, inherited from `scifx/Arturo-Future` | dropped: upstream's table has eleven keys, so `inspect now` matches |
| `d\Day`, `d\Month` raised *Key Error* | the capitalised keys work (`"Friday"`, `"October"`) |
| `d\nanosecond` raised *Key Error* | works (`microsecond * 1000`) |
| `d\utc` returned a naive `:date` (`2020-10-23T12:16:13`) | the signed offset in seconds (`7200`) |
| `d\days` correct (0-based yearday), but untested | pinned by `tools/datearith_parity.py` |

### Collections + Iterators: what the gate found

Both modules were re-checked the same way (`tools/example_assertions.py`), and
the first run was **not** clean: 19 Collections builtins and 4 Iterators
builtins were affected, 13 snippets errored.

Most of it was the *instrument* again, in one place: pyart stores upstream's
`..........` sections as separate `example` entries, and the gate ran each one
as its own program.  Upstream runs them in one interpreter, one after the
other, so `sort`'s second section sorts the `a` the first declared and
`decouple` uses the `c` that `couple` built.  Running them apart reported Name
Errors the documentation never wrote.  The gate now groups sections per
builtin, and `tools/examples_check.py` joins them the same way (which also cut
its failure count from 121 to 67).

The rest was **real**:

| Was | Now |
|---|---|
| `drop take first last empty? contains? in? index key? slice repeat reverse` declared no `:binary` | declared, matching `Collections.nim` (`take`/`drop`/`slice`/`reverse` also *return* binary) |
| `drop`/`take` returned `:object`, which upstream never lists | dropped |
| `in?` still missed `:binary` (it has its own `pymeta`) | fixed |
| `map`/`select`/`filter` returned `:object` | `{Block, Nothing}` / `{Any, Block, Nothing}` as upstream |
| 15 iterator signatures gained `:binary` | reverted: only `loop` and `map` accept it |
| `drop`/`first`/`take`/`empty?`/`insert`/`contains?`/`in?` examples carried fork-only sections (`it: iterator ...`) | replaced with upstream's text, verbatim |
| `encode.url.slashes` read as "turn escaping off" | turns it **on** (`Crypto.nim:133`, `helpers/url.nim:58`) |
| `enumerate 1..10000000` took 43s | 15s: the compiled `count` plan counts without materialising a 5M-item block |

`encode`'s example is a documentation defect, not an implementation one: it
documents `%2F` for `encode.url` without `.slashes`, while upstream's own
`urlencode` defaults `encodeSlashes` to false.  Catalogued as §7aa and pinned.

Two instrumentation gaps were closed while doing this:

* a marked "cannot run" example was still *executed* with the full timeout, so
  `loop.forever` reported `TIMEOUT` instead of the catalogue entry it was
  marked with; marked cases now get a short leash and a timeout counts as the
  documented outcome;
* `enumerate`'s ten-million-iteration example is correct but heavy, and was
  being scored as a hang.  It has its own `; NOTE: correct but slow` marker and
  a longer budget - not a correctness waiver.

### Parser defect found while verifying `pad`

`pad.with:\`0\` "123" 5` padded to 123 characters.  Root cause was not `pad`:
every backticked literal produced a **second, empty** `Unit('')` token

```
`0` "123"   ->  Unit('0')  Unit('')  String('123')
1`kg`       ->  Quantity(1, 'kg`')      # closing backtick inside the unit name
```

so the extra unit silently stole the first positional argument of the call.
`src/vm/parse.nim:1101` handles a bare backtick literal as `parseUnit` +
`newUnit`, and a quantity unit ends at the closing backtick, so both spellings
are fixed in `arturo/parser.py`; `1`kg``, `1.5`m``, `1:2`kg``, `5/2`m`` and
`` `0` `` now tokenise to exactly one value.
