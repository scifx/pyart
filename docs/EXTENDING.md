# Extending pyart with Python functions

This document is the contract for turning a Python function into a first-class
Arturo word with `@pyword`. For the short version see the "Extending the
library" section of the README.

## Quick start

```python
from arturo import Interpreter, pyword

@pyword
def slugify(text: str) -> str:
    """convert TEXT to a url-safe slug"""
    import re
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")

interp = Interpreter()
interp.exec('print slugify "Hello, World!"')   # hello-world
```

`Interpreter()` automatically registers every `@pyword`-decorated function it
sees (they are collected in a pending list at decoration time). Use
`interp.register_python(fn)` to register at runtime, or
`interp.install_pyword(handle=fn, ...)` for a mapping-style spelling.

## The mapping rules

### Parameters

| Python | Arturo |
| --- | --- |
| positional parameter (no default) | positional argument; count = word arity |
| keyword-only parameter **with** default | attribute (`.name`, or `.name:value` for valued attributes) |
| positional parameter **with** default | ❌ rejected at decoration time |
| `*args` / `**kwargs` | ❌ rejected at decoration time |
| first parameter `ev: "Evaluator"` | raw evaluator access (not an argument) |

Arturo has no optional positional arguments, which is why defaults must live
on keyword-only parameters (attributes are always optional).

Type annotations drive conversion; see `arturo/marshal.py`:

| annotation | conversion |
| --- | --- |
| `str` / `int` / `float` / `bool` / `bytes` / `list` / `dict` | both ways |
| unannotated | raw `arturo.values.Value` pass-through |
| `Optional[X]` | `null` accepted, otherwise `X` |
| `Value` subclass | pass-through, no conversion |
| `Any` / missing | inferred per kind |

Non-`bool` attribute defaults are valued attributes:
`def f(x, *, chunk: int = 8)` gives `f.chunk:4`. A `bool` default is a
presence flag: `def f(x, *, shout: bool = False)` gives `f.shout`.

### Return value

| Python return | Arturo value |
| --- | --- |
| `V.Value` instance | returned unchanged |
| `None` | `void` (nothing pushed; same convention as the builtins) |
| `Optional[X]` returning `None` | `null` |
| anything else | converted per the return annotation; unknown shapes are stringified |

### Errors

Uncaught exceptions never escape as bare tracebacks: `KeyError` → Key Error,
`IndexError` → Index Error, `TypeError` → Type Error, `ValueError` → Value
Error, `OSError` → File Error, anything else → Python Error. Arturo errors
raised inside the callee pass through unchanged.

## Reflection

`@pyword` fills in the same metadata Arturo's own reflection reads, so with
zero extra work:

```console
arturo> print info.get 'slugify
[name:slugify ... args:[text:[:string]] attrs:[] returns:[:string] example:[]]
arturo> print info.get 'repeat
[name:repeat ... args:[text:[:string]] attrs:[times:[types:[:integer] ...] shout:[types:[:logical] ...]] returns:[:string] example:[...]]
```

* `arity` (the builtin) reports the positional-argument count;
* `symbols` lists the word;
* `info.get`/`info` show description (first docstring line), example (the
  rest of the docstring), args (annotated), attrs (keyword-only parameters),
  returns.

### Where `info.get` metadata actually comes from (resolution order)

pyyart resolves every field independently, in this order:

1. **The word's own registration metadata** — for `@pyword` functions and
   `@pymeta`-annotated raw impls (attribute types from keyword-only
   parameters, `returns:` annotations, docstring description).
2. **`arturo/builtin_docs.json`** — the pinned upstream declaration
   (generated from the pinned Arturo revision; the approved metadata source of
   truth). Everything not provided by the registration — `args` types,
   `examples`, `module`, `line`/`source`, docs for flags, and `returns` for
   words that declare none — is read live from there at `info.get` time.
3. **`SIGNATURES.get(name)`** (`arturo/signatures.py`, cheap-import table) as
   a last resort for generic `:any` argument placeholders.

Practical consequence: upstream `@impl` builtins get complete, honest
reflection **without** any decorator — the JSON already carries their
contracts. Decorating all 286 upstream registration sites with copies of the
same data would duplicate the source of truth into source code and drift
silently; the machinery falls back instead. Decorators are for what the JSON
*cannot* know: pyart-extension words, factories with computed names, and
dotted extension aliases.

A registration may *narrow* the docs honestly — e.g. `@builtin(..., attrs=[...])`
makes `info.get` show only the implemented attribute subset (types/flags from
the docs, missing ones shown as bare `:logical` declarations). It never
*widens* what the docs show.

## Raw evaluators and factories (`@pymeta`)

Words whose implementation genuinely needs the evaluator (control flow,
in-place mutation, `do_block`, factories generating many words) can't use the
typed-annotation convention. Keep the raw `(ev, args) -> Value` signature and
attach the same metadata with `@pymeta`:

```python
@pymeta(name="parse.json", args={"text": ":string"}, returns=":any",
        doc="parse JSON text into a value (pyart extension)")
@builtin("parse.json", arity=1)
def _parse_json(ev, args):
    return json_to_value(V.to_string(args[0]))
```

`@pymeta` accepts `args` (`{name: ':type'}`, `[':a', ':b']` for unions),
`returns`, `attrs` (list of flag names, or `{name: {"types": [...], "description": ...}}`),
`example` (str or list[str]) and `doc` (defaults to the first docstring line).
Dotted extension names (`read.json`) must use `@pymeta` (see "word names").

## Word names

Names are validated by round-tripping through the real lexer. A name that
isn't exactly one `word` token is rejected:

* `-` is infix minus (`tail-log` parses as three tokens),
* `.` attaches an attribute to the previous word (`read.json` is word+attr),
* `:` makes a label, `,`/`;`/whitespace end tokens.

Use `read.json`-style dotted words as attributes on a base word (as the
standard `read.json` does), and pick plain words (`tailLog`, `tail_log`) for
new extension words.

## Notes and limitations

* Registering words bumps the library version, so cached AST trees built
  before registration are invalidated; register before running user code.
* `@pyword` functions are registered once per `Interpreter` (idempotent but
  not free — avoid decorating hot-path redefinitions in tight loops).
* The interactive REPL's completion table (`DECLARED_ARITY`) is not yet
  synced from `@pyword` registrations; `info.get`/`arity`/`symbols` are.
* Global pending-registration order follows decoration (import) order.
* `@pymeta` on a word that also exists in the upstream docs does **not** hide
  the upstream docs: `info` merges "declared implemented attributes" (shown
  with descriptions from the docs), never more than what the word declares.
* Extension words are pyart-only by definition; they carry no upstream
  compatibility guarantee.
