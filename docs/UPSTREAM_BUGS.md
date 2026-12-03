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

## Summary

| # | Area | Impact | Status in pyart |
|---|------|--------|-----------------|
| 1 | `ensure` pops an empty stack | hang / SIGKILL | raises a clean Assertion Error |
| 2 | `!!` tokenised, unhandled | symbol value instead of construct | not reproduced |
| 3a | `contains?` / `in?` example | cannot run | kept verbatim |
| 3b | `insert` example | cannot run | kept verbatim |
| 3c | `loop.forever` example | never terminates | kept verbatim |
| 3d | `write.json` example | `myData` undefined | kept verbatim |
| 5a | `.buffer`/`.seek`/`.stream` in `read`/`write` examples | attributes do not exist | ignored, like upstream |
| 6a | `and?` example | stray `]` | annotated |
| 6b | `nand?`/`nor?`/`xnor?`/`xor?` examples | unterminated string | annotated |
| 6c | `angle` example | `to complex` (needs colon) | annotated |
| 6d | `join` example | REPL transcript | annotated |
| 4 | no CI execution of examples | §3 stays hidden | gated in `tools/examples_check.py` |
