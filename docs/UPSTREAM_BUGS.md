# Upstream Arturo — defects found while porting to Python

Defects found in the **reference implementation** of Arturo while porting its
standard library to Python (this repository, `pyart`).

Everything below was verified against the upstream source and is reported so
it can be fixed upstream. pyart intentionally does **not** reproduce the
harmful behaviours; each entry says what pyart does instead.

* Upstream: `https://github.com/arturo-lang/arturo`
* Version: `0.10.1-dev`, revision `180`
* Commit inspected: `1b721f88997ea5a962acff365fe843d41b89aa24` (2026-12-02)
* Method: reading the upstream source; the runtime observations in §1 were
  made against the reference binary (a build of this revision) and are
  reported with the reasoning that explains them, so they can be re-checked
  from the source alone.

> **Evidence note.** §1's hang was observed directly, repeatedly, against a
> reference build of this revision (exit 137 / SIGKILL). The binary is not
> reproduced here; the source-level explanation in §1 is self-contained, so
> please verify with `arturo -e 'ensure [print "x"]'` on a fresh build.
> §2-§3 are pure source/text observations and need no runtime check.

Severity is my own judgement; the numbering is just for reference in this
document.

---

## 1. `ensure` reads past the bottom of the stack — hangs or crashes

**Severity: high.** Reachable from ordinary user code; the process never
terminates and has to be killed.

`ensure` is specified to run its argument and fail the assertion when the
result is false. The implementation (`src/library/Core.nim:611-643`)
executes the block and then unconditionally pops:

```nim
execUnscoped(x)
if isFalse(stack.pop()):
    Error_AssertionFailed(x.codify())
```

`execUnscoped` (`src/vm/exec.nim:351`) runs the block **unscoped**, so a
statement's value reaches the shared stack only when that statement is one
that pushes. A block whose last statement produces no value — `print`,
`do []`, a bare store — leaves nothing, and `stack.pop()` is a bare
pointer decrement with **no underflow check** (`src/vm/stack.nim:82`):

```nim
template pop*(): Value =
    SP -= 1
    move Stack[SP]
```

With `SP` already 0 this reads memory below the stack. The reference binary
then hangs and is killed by SIGKILL (exit 137); it does not raise an error.

### Reproduction

Any of these hangs the reference binary:

```arturo
ensure [print "x"]
ensure -> print "x"
ensure [do []]
```

A store is the more surprising case, because it *does* leave a value behind
and the result should be deterministic:

```arturo
ensure [x: 1]          ; hangs
```

It also happens inside a function body, which is the shape real code has:

```arturo
f: $[x][
    ensure [x > 0]
    return x * 2
]
print f 5      ; 10
print f -1     ; hangs here
```

### Note on `unstack`

The same source already shows how to do this correctly — `unstack`
(`src/library/Core.nim:1555`) checks before touching the stack:

```nim
if Stack[0..SP-1].len < x.i:
    Error_StackUnderflow()
```

So the check exists in the file, `ensure` simply does not use it.

### What pyart does

Treats "the block produced no value" as a failed assertion and raises a
normal Assertion Error. This is a one-line difference in semantics for a
case upstream does not define; the important part is that it terminates.

### Possible fix upstream

Check the stack depth before popping, or have `execUnscoped` report whether
it left a value, and treat "no value" as a failed assertion:

```nim
let before = SP
execUnscoped(x)
if SP <= before or isFalse(stack.pop()):
    Error_AssertionFailed(...)
```

---

## 2. `!!` is tokenised but never handled by the compiler

**Severity: low** (no hang, but a symbol reaches the AST stage unhandled).

The lexer produces the symbol (`src/vm/parse.nim:628-631`):

```nim
of '!'  :
    if p.buf[pos+1]=='!':
        inc(pos)
        p.symbol = doubleexclamation
    else:
        p.symbol = exclamation
```

and it is defined in `src/vm/values/custom/vsymbol.nim:63`
(`doubleexclamation = "!!"`). But `src/vm/ast.nim` has **no** branch for it —
the symbol switch handles `doublecolon`, `arrowright`, `thickarrowright`,
`pipe`, `exclamation` and then falls through to the alias/constant path.
`grep -n doubleexclamation src/vm/ast.nim` returns nothing.

Effect: `!!` falls into the generic terminal branch and ends up as a plain
symbol value instead of the intended (presumably "execute twice" or similar)
construct.

### Possible fix upstream

Either implement the branch in `src/vm/ast.nim`, or stop tokenising it as a
distinct symbol until it means something.

---

## 3. Documentation examples that cannot run

**Severity: low individually**, but they cost real time: they are copied
into translations and ports, and there is no CI that executes them.

Upstream CI (`.github/workflows/ci.yml`) runs `tests/`, but does **not**
execute the `info` examples. `tools/spotWrongExamples.art` only looks for
indentation mistakes; it does not evaluate anything. So a broken example can
live indefinitely.

### 3a. `contains?` / `in?` — variable defined as `user`, used as `dict`

`src/library/Collections.nim:2720-2729` (`contains?`) and the `in?` example
at `:2880`:

```arturo
user: #[
    name: "John"
    surname: "Doe"
]

contains? dict "John"       ; => true
contains? dict "Paul"       ; => false

contains? keys dict "name"  ; => true
```

`dict` is never defined — the block is bound to `user`. Either rename the
bindings to `dict` or the uses to `user`.

### 3b. `insert` — undefined identifier inside the dictionary

`src/library/Collections.nim:1047-1050`:

```arturo
dict: #[
    name: John
]

insert 'dict 'name "Jane"
; dict: [name: "Jane"]
```

`John` is an unquoted word here, so it is looked up as a symbol and does not
exist. In the `define`/`to` examples the same field is written as a string
(`name: "John"`). Probably it should be `name: "John"`.

(Separately, the comment `; dict: [name: "Jane"]` looks wrong even once the
example runs — `insert` replaces the key, so the result is `[name: "Jane"]`
with the *new* value, which the comment does show; but the word `dict:` at
the start reads like a re-definition rather than the printed value.)

### 3c. An example that never terminates by design

`Iterators.nim`, the `loop` example:

```arturo
loop.forever [1 2 3] => print
; 1 2 3 1 2 3 1 2 3 ...
```

This is correct as documentation, but it means any tool that blindly
executes examples will hang. Worth marking explicitly (the `..........`
convention or a comment) if examples are ever executed in CI.

---

### 3d. `write` — undefined identifier `myData`

`src/library/Files.nim:557` (`write`):

```arturo
; we can also write any type of data as JSON
write.json myData "data.json"
```

`myData` is not defined anywhere in the snippet, and it is not one of the
example's `..........`-separated sections either — the three sections are
`write` (plain), `write.json myData` and `write.append`, none of which binds
it. `myData` only ever appears elsewhere in the codebase as a *printed*
value (`Core.nim:374`, `print (myData) ?? defaultData`), never as a binding.
Any value would do; the example needs one.

## 4. Suggestion: execute examples in CI

Not a defect, but the root cause of §3 surviving.

The `example` strings in `src/library/*.nim` are effectively untested
documentation. A check that parses each example, runs it with a timeout, and
compares stdout to the comment could run per-library and would have caught
3a and 3b immediately.

Two conventions would need to be honoured for that to work:

* `..........` separates independent snippets (they currently share a
  namespace when concatenated, which is what hides 3c's predecessor — a bare
  `a` that *looks* undefined but is defined in an earlier snippet).
* The `; >> Kind | ...` / `;        error |` marker means the example is
  *expected* to abort with that error (used by `ensure.that`, `constructor`,
  `is`).

---

## 5. Attributes documented but not implemented in the file/path libraries

Found while auditing `Files.nim` / `Paths.nim` for parity. These are not
crashes: they are places where the *documentation* claims behaviour that the
implementation cannot deliver, which is the same class of problem as §3 and
has the same root cause (nothing executes the examples).

### 5a. `read`/`write` examples use `.buffer`, `.seek`, `.stream` — which do not exist

`Files.nim` documents six examples built on these three attributes:

```arturo
lines:   read.lines.stream "somefile.txt"      # read, Files.nim
chunks:  read.buffer:4 "somefile.txt"
later:   read.buffer:4.seek:8 "somefile.txt"
bytes:   read.binary.buffer:1024 "image.bin"
chunks:  read.buffer:4 "source.txt" ; write.buffer:4 chunks "copy.txt"
```

but neither `read` nor `write` declares them: the `attrs` blocks list
`lines/json/csv/delimiter/withHeaders/html/xml/markdown/toml/bytecode/
binary/file/async` for `read` and `append/directory/json/compact/binary/
async` for `write`. A grep for `"buffer"`, `"seek"` and `"stream"` across
`src/` returns nothing outside these example strings. Since an unknown
attribute is simply ignored by the VM, all six examples *appear* to work:
each one runs, reads the whole file, and `first` happily returns a chunk of
it. The examples are the only place these attributes are mentioned.

(Streaming is a feature of the `scifx/Arturo-Future` fork, built on the
core semantics; it is not present in this upstream revision.)

### 5b. `read.csv` delimiter attribute is `:char`, not a one-character `:string`

`read` declares `"delimiter": ({Char}, ...)`, so the valid spelling is
`read.csv.delimiter:';'`. pyart accepts that spelling; this is noted only
because a *string* delimiter is a tempting and silently different thing.
Reported for completeness, not as a defect.

---

## 6. More documentation examples that cannot run (Logic / Numbers / Strings)

Same class as §3, found by executing every example of the Arithmetic,
Bitwise, Crypto, Logic, Numbers, Strings and Dates modules (134 builtins,
239 examples).  Each is annotated in place with a `; NOTE: upstream doc
defect` line; the example code stays exactly as upstream wrote it.

### 6a. `and?` — the block is closed twice

`src/library/Logic.nim:88-90`:

```arturo
if and? x=2 y>5 [
    print "yep, that's correct!"]
]
```

The `]` at the end of the `print` line already closes the `if` block, so the
following `]` is stray.

### 6b. `nand?` / `nor?` / `xnor?` / `xor?` — an unterminated string literal

`src/library/Logic.nim`, the `switch` examples:

```arturo
switch nand? x=2 y=3 
    -> print "yep, that's correct!"
    -> print "nope, that's not correct
```

The last string literal is never closed, so the whole example is a syntax
error.  All four predicates have the same typo.

### 6c. `angle` — `to complex` instead of `to :complex`

`src/library/Numbers.nim:235`:

```arturo
a: to complex [1 1]     ; a: 1.0+1.0i
```

`to` (`src/library/Types.nim:352-353`) accepts `type : {Type,Block}`, so the
argument must be the *type* value `:complex`, not the bare word `complex`.
This is the only place in the whole library that writes `to <word>` without
the colon.

### 6d. `join` — a REPL session transcript, not a script

`src/library/Strings.nim:364`:

```arturo
$> join.lines ["# Recipe", "", "1. Apple", "2. Banana"]
=> # Recipe
...
```

`$>` is the interactive prompt and `=>` a result marker; neither is Arturo
syntax, so the snippet cannot be executed as written.  (This is also why a
"run every example" gate needs to know about it.)

---

## 7. Numbers / Strings: documented values that the same source cannot produce

These are not annotation targets (the example *runs*); they are cases where the
documented output and the implementation in the same file disagree.  pyart
follows the implementation where an independent golden exists.

### 7a. `acsech` calls the wrong function

`src/library/Numbers.nim:180`:

```nim
builtin "acsech", ... :
    processTrigonometric(arccsch)      # <- hyperbolic *cosecant*, not secant
```

The example is internally inconsistent - it cannot all come from one function:

```
print acsech 0              ; inf
print acsech 1.0            ; 0.0                  <- arcsech(1.0) = acosh(1) = 0
print acsech 10             ; 0.09983407889920758  <- arccsch(10) = asinh(0.1)
```

`acosh(1/10)` is not even a real number, so line 3 can only be `arccsch`,
while line 2 can only be `arcsech`.  Two of the three values agree with the
implementation, so pyart follows the source: `acsech 1.0` → `0.8814…`
(`asinh(1)`).  `asech` is unaffected - it really does call `arccosh`.

### 7b. `hash` documented digests are stale

`src/library/Crypto.nim:219` documents `hash "hello"` → `613153351`,
`hash [1 2 3]` → `645676735036410` and `hash 123` → `123`.  The repository's own
golden file `tests/unittests/lib.crypto.res` records

```
3720865445006852334     ; hash "Hello world"
-9069675719017896973    ; hash "hello world"
-2167075274812200822    ; hash [1 2 3]
```

pyart reproduces the golden values bit-exactly (`nimhash.hash_value`), so the
doc comments are simply older than the current hash function.

### 7c. `inf` / `-inf` in examples

Eight examples of the reciprocal trigonometric functions document `inf`
(`csech 0`, `atanh 1`, `ln 0`, `log 0 10`, …).  `src/vm/values/printable.nim:118`
prints a float infinity as `∞`:

```nim
of Floating : 
    if v.f==Inf: return "∞"
```

so the real output is `∞` / `neg ∞`.  `infinite?` accepts both spellings, which
is why the typo survived.

### 7d. Float literals in examples are shortened

Most `Numbers` examples document a value rounded to 15–16 significant digits
(`acos 0` → `1.570796326794897`, `sqrt 1.45` → `1.20415945787923`).  The
repository's golden output shows 17 significant digits
(`tests/unittests/lib.arithmetic.bignum.res`: `1.1805916207174113e+21`), i.e.
the current binary prints the shortest round-tripping form.  The documented
digits are `%.16g` of the correct value, so they were produced by an older
build.  pyart prints the shortest round-tripping form, matching the current
goldens.  This affects 53 documented values across `acos`, `acosh`, `asin`,
`atan`, `cosh`, `sin`, `sinh`, `sqrt`, `tan`, `tanh`, `sec`, `csec`, `ctan`,
`ctanh`, `exp`, `hypot`, … - and the same examples also carry the `inf`
defect of §7c.

`gamma 15` belongs here too: the docs say `87178291199.99985`, while `gamma`
is implemented as `push(newFloating(gamma(asFloat(x))))` and `14! =
87178291200.0` exactly.

### 7e. `sin` complex example is `sech`'s output

`src/library/Numbers.nim`, `builtin "sin"`, second part:

```
sin to :complex @[pi 1]
; => 0.4983370305551868-0.5910838417210451i
```

That value is `sech(1+i)` (it appears verbatim in `sech`'s own example).  The
correct `sin(π+i)` is `1.8897e-16 - 1.1752i`, i.e. `sinh`'s documented output
with the sign flipped.  pyart returns the mathematically correct value.

### 7f. `atan2 1 1.5` documented as `0.9827937232473291`

The source's own example says `0.5880026035475675` and that is what the
implementation (`arctan2(asFloat(x), asFloat(y))`) computes.  A local copy of
that doc string had `0.9827937232473291`; it is corrected in
`arturo/builtins/numbers.py`.

### 7g. `pad.with:\`0\`` is not a character

`src/library/Strings.nim:686` declares `.with : ({Char}, "pad with given
character")`, but the example is `pad.with:\`0\` …`.  `src/vm/parse.nim:1101`
parses backticked text as a **Unit**, not a Char, so `aWith.c` would fail
upstream.  pyart accepts the attribute and pads with its text (`00123`, the
documented result).

### 7i. `outdent` calls two functions that do not exist

`src/library/Strings.nim:656-672` calls `indentation(...)` and
`unindent(...)`, but neither is defined anywhere in the tree (the fork has no
definition either) and neither comes from `stdunicode`/`strutils`:

```nim
count = indentation(x.s)                       # no such proc
push(newString(unindent(x.s, count, padding))) # no such proc
```

The documented outputs are therefore the only evidence of intent, and they are
not self-consistent with a "remove `count` units from each line" reading:

```
print outdent {:            print outdent.n:1 {:
    one                         one
        two                         two
        three                       three
:}                          :}
; one                       ;  one          <- 4 spaces -> 1
;     two                   ;      two      <- 8 spaces -> 5
;     three                 ;      three
```

`.n:1` removes **3** spaces, not 1 and not 4.  pyart removes `count` spaces
(the plain reading of "unpad by given number of spaces"), which matches the
no-attribute example exactly and differs from the `.n:1` one by 2 spaces.

### 7h. `unescape` example renders a tab as spaces

```
print unescape "a\\nb\\tc"
; a
; b   c
```

`strutils.unescape` maps `\t` to a real tab, so the second line is `b<TAB>c`,
not `b` + three spaces.

### 7j. `sub`'s date example documents a float where `codify` writes a quantity

`src/library/Arithmetic.nim` (**scifx/Arturo-Future**; the official tree has no
date arithmetic at all, see §8):

```
print (d2 - d1) --> `day
; 11084.0`day
```

`codify(q: Quantity)` (`vm/values/custom/vquantity.nim:761`) writes
``($q.original).replace("/", ":") & "`" & codify(q.atoms)`` - and `$` of a
`VRational` whose denominator is 1 is the plain integer (`stringify`, line
1132).  So the value codifies as ``11084`day``; the `.0` cannot come out of
this code path.  pyart writes ``11084`day`` (16 more characters of evidence:
`datearith_parity.py` pins `11084 = scalar delta --> `day`).

### 7k. `after` / `before` examples carry the wrong UTC offset and stray seconds

`src/library/Dates.nim`, `builtin "after"` / `builtin "before"`:

```
print now                      ; 2021-03-22T11:25:30+01:00
print after.weeks:2 now        ; 2021-04-05T11:25:42+02:00   <- 42 s, +02:00
print before.weeks:2 now       ; 2021-03-08T11:27:14+01:00   <- 14 s
print before.years:1 now       ; 2020-03-22T11:27:23+01:00   <- 23 s
```

Two independent problems:

1. **The offset flips to `+02:00` in April** while the starting date is `+01:00`
   (CET).  Adding a `TimeInterval` to a `DateTime` in Nim's `times` module
   changes the *instant*, never the `utcOffset` field - only `.inZone()` does.
   A `+02:00` result is unreachable from a `+01:00` input through
   `dt + initTimeInterval(weeks = 2)`.
2. **The seconds differ on every line** (`30` → `42`, `14`, `23`) for an
   operation that only adds whole weeks and years.  They look like leftovers
   from copying three separate `now` readings into one example - the three
   deltas (`+12`, `-16`, `-7` s) are exactly what three separate runs would
   produce.

pyart keeps the offset and the time of day, which is the only behaviour the
implementation can have.

### 7l. `now`'s `inspect` dump is stale and self-contradictory

`src/library/Dates.nim`, `builtin "now"`:

```
print now           ; 2020-10-23T14:16:13+02:00

time: now
inspect time

; [ :date
;       hour        : 14 :integer
;       minute      : 16 :integer
;       second      : 55 :integer          <- the line above prints 13
;       nanosecond  : 82373000 :integer
;       day         : 23 :integer
;       Day         : Friday :string
;       month       : 10 :integer
;       Month       : October :string
;       year        : 2020 :integer
;       utc         : -7200 :integer       <- a +02:00 date
; ]
```

Five defects in one block:

1. `second: 55` contradicts `second: 13` two lines above (a separate `now`
   reading was pasted in).
2. **`days` is missing.**  `newDate` (`values/value.nim:552-563`) always adds
   it (`"days": newInteger(dt.yearday)`), so a real dump has eleven keys.
3. **`utc` has the sign flipped.**  The table stores `dt.utcOffset`, which for
   `+02:00` is `+7200`.  `-7200` is what `1.utcOffset`-style reverse arithmetic
   would give, not what the field holds.
4. The indentation is six spaces, while `dump` writes `INDENT = "    "`
   (`printable.nim:84`) per level - a top-level block gets four.
5. `dumpBlockEnd` writes the closing `]` at `level - 1` indents, so the `; ]`
   line should not be indented at all at top level.

pyart prints exactly what `dump` prints: eleven keys in `newDate`'s order, four
spaces of indent, `utc` signed.

### 7m. `match`'s nested-dictionary dump is tab-aligned

`src/library/Logic.nim`, `builtin "match"`:

```
; [ :block
;    [:dictionary
;        numA  :       123 :string
;        numB  :       456 :string]
```

The gaps between the key and the colon are **tabs** in the source, while
`dump` writes `alignLeft(key & " ", maxLen)`, i.e. spaces.  The alignment
column is also wrong for the values shown (it lines up for a narrower key
column than `dump` computes).  This is cosmetic, but it makes the documented
block impossible to reproduce.

### 7n. `pop`'s `inspect` dumps are indented with eight spaces

`src/library/Collections.nim`, `builtin "pop"`:

```
; [ :block
;         0 :integer
;         1 :integer
```

`dump` writes `INDENT = "    "` (`printable.nim:84`) once per level, so a
top-level block's items get four spaces, which is what the `.res` goldens show
(`tests/unittests/cmdline.res:15`).  The example also shows `inspect b` as a
`; ...` comment after a *blank line*, which the checker reads as that
statement's output, while `inspect` has its own dump.

### 7o. `set` echoes a value although it returns nothing

`builtin "set"` documents `set myDict 'name "Michael"   ; => [name: "Michael", age: 34]`,
but `set`'s `returns` is `{Nothing}` and the body's `SetArrayIndex` pushes
nothing.  The last section of the same example is also broken on its own terms:
`define :person [...]` binds `person` to the *word* `define`, so every later
statement of that section is a no-op.

### 7p. `split.at` on a Range documents a 2-D block

```
arr: 1..9
split.at:3 'arr
; => [ [1 2 3 4] [5 6 7 8 9] ]
```

`arr` holds a **Range**, and `split`'s Range branch does not have an `.at`
case at all - only `Inline`/`Block` do (`Collections.nim:2340-2360` pushes the
pair `newBlock(@[newBlock(...before), newBlock(...after)])`).  The documented
inner lists are also the wrong lengths (4 and 5 for a split at 3).

### 7q. `couple` / `decouple` document the tuple order reversed

`couple`'s body is `zip(x.a, y.a).map((z) => newBlock(@[z[0], z[1]]))`, i.e.
the *first* argument's item comes first, and `decouple` returns
`newBlock(@[newBlock(res[0]), newBlock(res[1])])`.  The examples document
`[[1 "one"] ...]` and a bare pair.  The reference test suite asserts the
implementation's order (`tests/unittests/lib.collections.art`:
`ensure -> [["one" 1] ...] = couple [...] [...]`), so the documentation is the
side that is wrong.

### 7r. `keys` writes a bare `=>` line

`builtin "keys"` documents `keys user` followed by `=> ["name" "surname"]` -
without the `;` every other example uses for the console's result marker.
Harmless in prose, but it is not the syntax the same file uses elsewhere.

### 7s. `contains?` / `in?` name a variable they never bind

`builtin "contains?"` and `builtin "in?"` both bind `user: #[...]` and then
read `dict`, which does not exist (`Collections.nim:2720`, `:2880`).  Both
sections can only raise *Name Error*; see also §3a.  `insert`'s second section
has the same shape with `name: John` written as a bare word (§3b).

### 7t. `shuffle` documents one particular random order

`; => [1 5 6 2 3 4 ]` and `; 5 9 2` are single draws.  The only property the
documentation can assert is that the items are preserved, which is what the
checker verifies.

### 7u. `unique.id` documents a concrete random id

`unique.id "user-"   ; => user-67915b7a409e222b2f9a6bed` - the suffix is
generated per call.

### 7v. `array.of: [3 4] 0` documents a *comment* as its value

```
x: array.of: [3 4] 0          ; initialize a 3x4 2D array
                                  ; with zeros
; => [[0 0 0 0] [0 0 0 0] [0 0 0 0]]
```

The inline comment is picked up as the step's expectation, so what the example
"documents" there is prose, not a value (the real value is the matrix printed
by the following `; =>` line, which pyart matches).

### 7w. `sample`'s second section documents one draw

`print sample ["apple" "appricot" "banana"]` is documented as `; apple`.

### 7x. `squeeze`'s in-place echo names the wrong symbol

```
arr: [4 2 1 1 3 6 6]
squeeze 'arr            ; a: [4 2 1 3 6]
```

The symbol is `arr`, and `squeeze` returns nothing in the in-place branch, so
`; a: [...]` is neither the symbol's name nor the call's value.

### 7y. `split.path`'s backslash example is not POSIX-portable

```
; windows only:
split.path "\\usr\\bin"       ; => ["usr" "bin"]
```

The example says so itself; on POSIX the two separators are ordinary
characters, and Arturo's own string parser consumes the backslash escapes, so
the input has no separator left to split on.

### 7z. `loop.with` documents output without the prefix it prints

```
loop.with:'i ["zero" "one" "two"] 'x [
    print ["item at:" i "=>" x]
]
; 0 => zero
```

The `print` above the section shows what the block writes
(`x => 1` for `["x =>" x]`), so the expected `0 => zero` is missing the literal
`"item at:"` the same block prints.

### 7aa. `encode.url` documents slash escaping that needs `.slashes`

```
print encode.url "http://foo bar/"
; http%3A%2F%2Ffoo+bar%2F
```

`Crypto.nim:132-138` forwards `hadAttr("slashes")` straight to
`urlencode(encodeSpaces=spaces, encodeSlashes=slashes)`, and `helpers/url.nim:58`
declares `encodeSlashes = false`.  Without the attribute `/` stays literal, so
the documented `%2F` requires `.slashes` - which the example does not write.
pyart follows the source (`encode.url.slashes` is what yields `%2F%2F`), and
the golden `.res` for `benchmarks/examples/rosetta/url encoding.art` (which
*does* pass `.slashes`) passes.

---

## Summary

| # | Area | Impact | Status in pyart |
|---|------|--------|-----------------|
| 1 | `ensure` pops an empty stack | hang / SIGKILL | raises a clean Assertion Error |
| 2 | `!!` tokenised, unhandled | symbol value instead of construct | not reproduced |
| 3a | `contains?` / `in?` example | cannot run | kept verbatim |
| 3b | `insert` example | cannot run | kept verbatim |
| 3c | `loop.forever` example | never terminates | kept verbatim, marked |
| 3d | `write.json` example | `myData` undefined | kept verbatim |
| 5a | `.buffer`/`.seek`/`.stream` in `read`/`write` examples | attributes do not exist | ignored, like upstream |
| 6a | `and?` example | stray `]` | annotated |
| 6b | `nand?`/`nor?`/`xnor?`/`xor?` examples | unterminated string | annotated |
| 6c | `angle` example | `to complex` (needs colon) | annotated |
| 6d | `join` example | REPL transcript | annotated |
| 4 | no CI execution of examples | §3 stays hidden | gated in `tools/examples_check.py` |
| 7a | `acsech` calls `arccsch` | wrong value | documented value |
| 7b | `hash` digests stale | wrong docs | matches golden `.res` |
| 7c | `inf` instead of `∞` | wrong docs | prints `∞` |
| 7d | float literals shortened | 53 values | prints round-trip form |
| 7e | `sin` complex example | wrong value | correct value |
| 7f | `atan2` doc value | wrong docs | corrected |
| 7g | `pad.with:\`0\`` not a Char | example unreliable | implemented |
| 7h | `unescape` tab shown as spaces | cosmetic | real tab |
| 7i | `outdent` calls undefined `indentation`/`unindent` | `.n` example unreachable | removes `count` spaces |
| 7j | `sub` date example documents ``11084.0`day`` | `.0` unreachable from `codify` | ``11084`day`` |
| 7k | `after`/`before` examples use a `+02:00` result and stray seconds | values unreachable | keeps offset and time of day |
| 7l | `now`'s `inspect` dump is stale | wrong `second`, no `days`, `utc` sign, indent | prints what `dump` prints |
| 7m | `match` dump is tab-aligned | unreproducible | space-aligned like `dump` |
| 7n | `pop` dumps indented 8 spaces | wrong indent | `dump`'s four |
| 7o | `set` echoes a value; `define :person [...]` binds the word | returns `{Nothing}` | pushes nothing |
| 7p | `split.at` on a Range documents a 2-D block | no Range `.at` branch | keeps the Range |
| 7q | `couple`/`decouple` tuple order reversed | contradicts its own test | `zip` order |
| 7r | `keys` writes a bare `=>` line | not the `;` syntax | accepted both ways |
| 7s | `contains?`/`in?` read an unbound `dict` | cannot run (§3a) | kept verbatim, marked |
| 7t | `shuffle` documents one draw | random | item multiset checked |
| 7u | `unique.id` documents a concrete id | random | prefix checked |
| 7v | `array.of: [3 4] 0` documents a comment as its value | prose | matrix matches |
| 7w | `sample` documents one draw | random | membership checked |
| 7x | `squeeze` in-place echo names `a`, not `arr` | wrong symbol | returns nothing |
| 7y | `split.path` backslash example | POSIX-incorrect | documented as windows-only |
| 7z | `loop.with` output drops the `"item at:"` prefix | suffix only | printed in full |
| 7aa | `encode.url` needs `.slashes` for `%2F` | `encodeSlashes=false` | needs `.slashes` |

