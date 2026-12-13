# Extending pyart with Python functions

This document is the contract for turning a Python function into a first-class
Arturo word. There are two paths: `@pyword` for **Python embedders** (below),
and `foreign` / `import.library` for **people writing Arturo**
("The Arturo-native way", further down). For the short version see the
"Extending the library" section of the README.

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
| anything else | converted per the return annotation; unknown shapes become live `:python` references (`numpy` scalars via `numbers.Number` become Arturo numbers) |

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
  returns. If the docstring contains Arturo `;;` data comments they are parsed
  with the same `reflection.parse_python_doc_comments` used by `foreign` and
  `import.library`, so all three paths produce identical metadata.

### Where `info.get` metadata comes from (resolution order)

pyart resolves every field independently, in this order:

1. **The word's own registration metadata** — for `@pyword` functions and
   `@pymeta`-annotated raw impls (attribute types from keyword-only
   parameters, `returns:` annotations, docstring description). Since
   Stage 3 every builtin in `arturo/builtins/` carries an inline `@pymeta`
   with its declared contract at the definition site (Arturo style —
   official Arturo keeps each function's declaration next to the function).
   Stubs (words with no implementation) are documented as such by the stub
   factory: `info.get` reports them as not implemented, shows no example,
   no attributes, and no `module`.
2. **`SIGNATURES.get(name)`** (`arturo/signatures.py`) as a last resort for
   generic `:any` argument placeholders — reachable only for words with no
   inline args (stubs).

There is no external metadata store. Earlier stages used a checked-in
`arturo/builtin_docs.json` snapshot of the upstream Nim declarations; it has
been fully removed and everything a word exposes is declared at its own
definition site. The `module:` field in `info.get` is derived from the
implementing `arturo.builtins` submodule (`numbers.py` → `Numbers`, and so
on); `line:`/`source:` are gone (they carried no real information upstream).

**Attribute exposure is strict and hand-verified.** An attribute appears in
`info.get` only when the word's implementation actually reads it
(hand-verified at each definition site on 2026-11-30):

* `@pymeta(..., attrs={"bold": {"types": [":logical"], "description": ...}})`
  exposes exactly those attributes, described inline.
* `@pymeta(..., attrs=[])` exposes *none* — the word has no implemented
  attribute. (Upstream's declared-but-unimplemented attributes are listed in
  a source comment at the definition site, e.g.
  `read` hides `.stream .iterator .buffer .seek .bytecode` until they are
  wired up.)
* A word that declares no attributes exposes none. The former
  `signatures.py` ATTRS table (upstream attrs) is deleted; stubs (words with
  no implementation) expose no attributes either.

No attribute is shown unless its word declares it - including for stubs
(unimplemented words show no attributes).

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
`returns`, `attrs` (list of flag names, or `{name: {"types": [...], "description": ...}}`;
`attrs=[]` hides every attribute — see "Attribute exposure is strict" above),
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

## The Arturo-native way (`foreign` / `import.library` / `repl.py`)

The `@pyword` API above is the **embedder** path: a Python host registers
words before running Arturo code. For humans writing Arturo there is a second,
language-native path with no Python decorators at all
(`docs/EXTENSION_PLAN.md` is the full design):

```arturo
sqrt: foreign "math.sqrt" [x :floating] :floating
print sqrt 16                                    ; 4.0

import.library 'slug!
print slug "Hello, World!"                      ; hello-world
print slug.sep:"_" "Hello, World!"               ; hello_world
```

* `foreign` returns an ordinary `:function` value. In pyart "native" means
  **Python** (upstream uses C). Its `[name :type ...]` block is simultaneously
  the arity, the type check and the reflection signature. `callback` is the
  reverse direction (an Arturo function handed to Python).
* `import` is the only loading word; `library` is one of its attributes.
  Plain `import 'name!` searches `~/.arturo/lib/` and `ARTURO_PATH` for
  `<name>.art` or `<name>/info.art` — installed **Arturo** libraries, like
  Python site-packages. `import.library` takes a **bare name** (looked up in
  the same directories as `<name>.py` or `<name>/__init__.py`, then as a
  Python module), a **`.py` file path**, or a **package folder path**.
  `.lean` returns a dictionary, `.only:` selects words, `.as:` renames them,
  `.force` overwrites. Any Python standard library module is allowed by
  default; third-party roots are opt-in via `Interpreter(python_libs=[...])`
  or `ARTURO_PYTHON_LIBS=numpy,tkinter`, and thread affinity via
  `Interpreter(dispatch=...)`.
* `.only:` / `.as:` on a **Python module** also select and rename individual
  functions, with arity and types inferred from `inspect.signature` — no
  Arturo-side signature repetition. Optional Python parameters are passed
  with `.kwargs:`. See `examples/wrappers/numpy-words.art` and
  `docs/WRAPPING_REVIEW.md`. A bare `import.library "math"!` still only
  registers the module as a `foreign` namespace.
* **Always put `!` after `import` / `import.library`** when the words are used
  later in the same compiled block. `!` is Arturo's execute marker: it wraps
  the rest in a `do` block so newly installed words get their arity. Without
  it the words are installed but the current AST cannot group their calls.
  REPL input lines and startup files are unaffected.
* Python objects that have no Arturo equivalent become `:python` values;
  `obj\field` / `obj\field: value` read and write attributes (with a
  `__getitem__` / `__setitem__` fallback for lists and dicts), and a `:python`
  value can be handed back to `foreign` as its symbol.

Libraries are plain Python. Public functions are bound as words, and Arturo
`;;` data comments inside their docstring become the word's `info.get`
signature, attribute descriptions and examples:

```python
import re

def slug(text: str, *, sep: str = "-") -> str:
    """convert TEXT to a url-safe slug
    ;; options: [
    ;;     sep: :string « separator to use instead of a dash
    ;; ]
    ;; returns: :string
    ;; example: {
    ;;     print slug "Hello, World!"            ; hello-world
    ;;     ....
    ;;     print slug.sep:"_" "Hello, World!"    ; hello_world
    ;; }
    """
    return re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)
```

No `import arturo`, no decorator, no registration call. See `examples/lib/`
for a single file, a package folder and a localized `.art` word list.

Two startup files extend the REPL before the first prompt, in this order:

| file | language | semantics |
| --- | --- | --- |
| `~/.arturo/repl.py` | Python | public functions become preset words (pyart addition) |
| `~/.arturo/repl.art` | Arturo | upstream `console.art` logic, unchanged; `Repl` settings are session-only |

Neither may break the session: a broken file prints one line and the other
still loads. `ARTURO_NO_PLUGINS=1` disables both. Note that the repository's
`arturo/repl.py` is the *REPL implementation*, not a startup file.

`tools/extension_docs.py` gates this contract: every new extension function
must declare a signature and at least one runnable example.

## Notes and limitations

* Registering words bumps the library version, so cached AST trees built
  before registration are invalidated; register before running user code.
* `@pyword` functions are registered once per `Interpreter` (idempotent but
  not free — avoid decorating hot-path redefinitions in tight loops).
* The interactive REPL's `help` / `lookup` / TAB completion read the **live**
  `Library` (so `@pyword`, `import.library` and `repl.py` words all appear);
  `info.get`/`arity`/`symbols` do too.
* Global pending-registration order follows decoration (import) order.
* `@pymeta` on a word that also exists in the upstream docs does **not** hide
  the upstream docs: `info` merges "declared implemented attributes" (shown
  with descriptions from the docs), never more than what the word declares.
* Extension words are pyart-only by definition; they carry no upstream
  compatibility guarantee.
