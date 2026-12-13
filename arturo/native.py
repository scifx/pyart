"""
native.py - pyart's Python-native FFI.

Upstream Arturo's ``foreign`` binds a *C* function and returns a
``:function`` value.  In pyart "native" means Python, so the same word binds
a Python callable.  This module is the whole implementation behind three
language-level things::

    sqrt: foreign "math.sqrt" [x :floating] :floating
    cb:   callback [x :integer] :integer 'twice
    import.library 'slug!

Design rules (docs/EXTENSION_PLAN.md):

* ``foreign`` returns an ordinary Arturo ``:function`` value - no registry
  API, no verb family, no plugin protocol.  Its ``[name :type ...]`` block is
  simultaneously the arity, the type check and the reflection signature.
* ``import`` is the only loading word; ``library`` is one of its attributes.
  A bare name resolves inside ``~/.arturo/lib`` (or ``ARTURO_PATH``), a path
  loads exactly that ``.py`` file or package, and a stdlib module name is
  added to the ``foreign`` lookup table.
* Any Python standard library module is allowed by default.  Third-party
  modules are allowed with ``Interpreter(python_libs=[...])``; host thread
  affinity with ``Interpreter(dispatch=...)``.
* Every generated word carries an Arturo ``;;`` doc-comment signature and at
  least one runnable example, readable through ``info.get``.

Only this module, ``values.PythonObject``, four small value hooks, and one
upstream arity special case in ``ast.py`` are needed; the language semantics
are untouched.
"""
from __future__ import annotations

import builtins as _py_builtins
import importlib
import importlib.util
import inspect
import numbers
import os
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import marshal
from . import py as _py
from . import reflection as _R
from . import values as V
from .evaluator import ArturoError, MISSING

_CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".arturo")
_LIB_DIR = os.path.join(_CONFIG_DIR, "lib")

# `import.library` searches these directories for a bare name, in order.
def library_dirs() -> List[str]:
    dirs = [_LIB_DIR]
    extra = os.environ.get("ARTURO_PATH", "")
    dirs.extend(p for p in extra.split(os.pathsep) if p)
    return dirs


def _stdlib_roots() -> set:
    roots = set(getattr(sys, "stdlib_module_names", ()))
    roots.update(getattr(sys, "builtin_module_names", ()))
    return roots


def _error(kind: str, message: str) -> ArturoError:
    return ArturoError(kind, message)


# ---------------------------------------------------------------------------
# Arturo <-> Python value conversion
# ---------------------------------------------------------------------------
#: Declared return types get a gentle Python-side conversion.  This matters
#: for subclasses of builtin types (``numpy.int64``, ``Decimal``, a custom
#: ``str`` subclass...) that ``marshal.to_value`` cannot classify on its own.
_CONVERTERS = {
    "floating": float, "integer": int, "string": str, "logical": bool,
    "block": list, "dictionary": dict, "binary": bytes,
}


def to_arturo(value: Any, ret: str = ":any") -> V.Value:
    """Python -> Arturo.  Unknown objects become ``:python`` references
    instead of being silently stringified (the old ``coerce_return`` bug)."""
    if isinstance(value, V.Value):
        return value
    if value is None:
        return V.NULL
    if ret == ":python":
        return V.PythonObject(value)
    expected = ret.lstrip(":")
    try:
        out = marshal.to_value(value)
    except TypeError:
        out = None
    if expected not in ("any", "nothing", "") and (out is None or out.kind != expected):
        converter = _CONVERTERS.get(expected)
        if converter is not None:
            try:
                out = marshal.to_value(converter(value))
            except (TypeError, ValueError, OverflowError):
                out = None
    if out is None and isinstance(value, numbers.Number):
        # numpy.int64 / numpy.float64 / Decimal / Fraction are `numbers.Number`
        # but not Python int/float.  With an undeclared return type they should
        # still round-trip as Arturo numbers, not as opaque objects.
        try:
            out = (V.Integer(int(value)) if isinstance(value, numbers.Integral)
                   else V.Floating(float(value)))
        except (TypeError, ValueError, OverflowError):
            out = None
    if out is None:
        return V.PythonObject(value)
    if expected in ("any", "nothing", ""):
        return out
    if out.kind != expected:
        # the same gentle widening upstream's FFI does for C numerics
        if expected == "floating" and out.kind == "integer":
            return V.Floating(float(out.data))
        if expected == "integer" and out.kind == "floating":
            return V.Integer(int(out.data))
        if expected == "string":
            return V.String(V.to_string(out))
        raise _error("Type Error",
                     f"foreign returned :{out.kind}, expected :{expected}")
    return out


def to_python(value: V.Value, types: Sequence[str] = ()) -> Any:
    """Arturo -> Python, with the declared ``[name :type]`` as a soft check."""
    if isinstance(value, V.PythonObject):
        return value.data
    expected = {t.lstrip(":") for t in types} if types else set()
    if not expected or "any" in expected:
        return marshal.from_value(value)
    kind = value.kind
    if kind not in expected:
        # literals/words are the idiomatic way to pass names to Python
        if "string" in expected and kind in ("literal", "word", "string", "symbolliteral"):
            return value.data
        if "logical" in expected and kind == "integer" and value.data in (0, 1):
            return bool(value.data)
        if "floating" in expected and kind == "integer":
            return float(value.data)
        if "integer" in expected and kind == "floating":
            return int(value.data)
        raise _error("Type Error",
                     f"foreign expects {', '.join(':' + t for t in sorted(expected))}, "
                     f"got :{kind}")
    return marshal.from_value(value)


def to_python_result(value: V.Value, ret: str = ":any") -> Any:
    """Arturo callback result -> Python object."""
    if isinstance(value, V.PythonObject):
        return value.data
    if ret == ":python":
        return value
    return marshal.from_value(value)


# ---------------------------------------------------------------------------
# `;;` doc comments on Python functions
# ---------------------------------------------------------------------------
def arturo_doc(fn: Callable) -> Dict[str, Any]:
    """Read a Python docstring written with Arturo ``;;`` data comments.

    The parser lives in ``reflection.py`` so `@pyword`, `import.library` and
    `foreign` all produce the very same ``info.get`` shape.
    """
    doc = _R.parse_python_doc_comments(fn)
    doc.setdefault("returns", [])
    doc.setdefault("options", [])
    doc.setdefault("example", [])
    return doc


def default_example(word: str, arity: int, attributes: Iterable[str] = ()) -> str:
    """A runnable example for a generated word with no ``;; example``."""
    args = " ".join(f"arg{i + 1}" for i in range(arity))
    call = f"{word} {args}".strip()
    return f"{call}    ; => ..."


def decorate_generated(fn: V.Function, doc: Dict[str, Any], *,
                       description: str = "", example: Sequence[str] = (),
                       returns: Sequence[str] = ()) -> V.Function:
    """Give a generated word an honest ``info.get`` signature + examples."""
    merged = dict(getattr(fn, "doc", None) or {})
    merged.update({key: value for key, value in doc.items() if value})
    merged.setdefault("description", description)
    merged.setdefault("returns", list(returns) or [":any"])
    merged.setdefault("options", [])
    if not merged.get("example"):
        merged["example"] = list(example) or [default_example(fn.name, fn.arity)]
    fn.doc = merged
    return fn


# ---------------------------------------------------------------------------
# `foreign` parameter blocks
# ---------------------------------------------------------------------------
def param_specs(block: V.Value) -> Tuple[List[Tuple[str, List[str]]], bool]:
    """``[x :floating y :string ...]`` -> ([(name, [types])], variadic).

    Kept deliberately small: Arturo's own ``ast.nim:449`` does the same for
    C declarations.  A parameter without a type is ``:any``.
    """
    if not isinstance(block, (V.Block, V.Inline)):
        raise _error("Type Error", "foreign expects a :block of parameters")
    specs: List[Tuple[str, List[str]]] = []
    current: Optional[str] = None
    types: List[str] = []
    variadic = False

    def flush() -> None:
        nonlocal current, types
        if current is not None:
            specs.append((current, list(types) or [":any"]))
        current, types = None, []

    for item in block.data:
        kind = item.kind
        if kind == "type":
            if current is not None:
                types.append(V.to_string(item))
            continue
        if isinstance(item, V.Symbol) and item.data in ("...", "->"):
            flush()
            if item.data == "...":
                variadic = True
            else:
                break
            continue
        flush()
        if kind in ("word", "literal", "symbolliteral", "string", "label"):
            current = item.data
        elif kind == "type":
            types.append(V.to_string(item))
        else:
            raise _error("Type Error",
                         f"foreign: unsupported parameter item :{kind}")
    flush()
    return specs, variadic


def param_arity(block: V.Value) -> int:
    """Arity of a ``foreign`` declaration (used by ``ast._update_arities``).

    Mirrors upstream ``ast.nim:449-470``: count ``Word``/``Literal`` params,
    ignore ``:type`` annotations, and add one for ``...``.
    """
    if not isinstance(block, (V.Block, V.Inline)):
        return 0
    count = 0
    for item in block.data:
        if isinstance(item, V.Symbol) and item.data == "->":
            break
        if isinstance(item, V.Symbol) and item.data == "...":
            count += 1
        elif item.kind != "type":
            count += 1
    return count


def return_spec(value: V.Value) -> str:
    if isinstance(value, V.Type) or value.kind == "type":
        return V.to_string(value)
    if isinstance(value, V.Block):
        parts = [V.to_string(item) for item in value.data]
        return parts[0] if parts else ":any"
    text = V.to_string(value).strip()
    return text if text.startswith(":") else ":" + (text or "any")


def symbol_name(value: V.Value) -> str:
    if isinstance(value, V.PythonObject):
        return ""
    if value.kind in ("string", "literal", "word", "symbolliteral", "pathliteral"):
        return V.to_string(value)
    raise _error("Type Error", f"foreign: cannot use :{value.kind} as a symbol")


# ---------------------------------------------------------------------------
# Native state (one per Interpreter)
# ---------------------------------------------------------------------------
class NativeState:
    """Loaded modules, the ``foreign`` lookup table and host dispatch."""

    def __init__(self, python_libs: Iterable[str] = (),
                 dispatch: Optional[Callable] = None):
        # Third-party roots are opt-in.  `ARTURO_PYTHON_LIBS=numpy,tkinter`
        # lets the CLI / REPL use them without changing host code.
        env_roots = {part.strip()
                     for part in os.environ.get("ARTURO_PYTHON_LIBS", "").split(",")
                     if part.strip()}
        self.python_libs = set(python_libs or ()) | env_roots
        self.dispatch = dispatch
        #: bare name -> loaded module/object, searched by ``foreign 'symbol``
        self.loaded: Dict[str, Any] = {}
        self._roots = _stdlib_roots()

    # -- module loading ---------------------------------------------------
    def allowed(self, root: str) -> bool:
        return (root in self.loaded or root in self.python_libs
                or root in self._roots or root == "__main__")

    def import_module(self, modname: str) -> Any:
        root = modname.split(".")[0]
        if not self.allowed(root):
            raise _error("Python Error",
                         f"module '{root}' is not a Python standard-library module; "
                         f"pass Interpreter(python_libs=['{root}']) to allow it")
        try:
            return importlib.import_module(modname)
        except ImportError as exc:
            raise _error("Import Error", f"cannot import Python module '{modname}': {exc}") from None
        except Exception as exc:
            raise _error("Python Error", f"{type(exc).__name__}: {exc}") from None

    def load_path(self, path: str, name: Optional[str] = None) -> Any:
        """Load a ``.py`` file or a package folder as a module."""
        path = os.path.abspath(os.path.expanduser(path))
        if os.path.isdir(path):
            init = os.path.join(path, "__init__.py")
            if not os.path.isfile(init):
                raise _error("Import Error",
                            f"{path}: a Python library folder needs __init__.py")
            spec = importlib.util.spec_from_file_location(
                name or os.path.basename(path), init,
                submodule_search_locations=[path])
        elif os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(
                name or os.path.splitext(os.path.basename(path))[0], path)
        else:
            raise _error("Import Error", f"cannot import: {path}")
        if spec is None or spec.loader is None:
            raise _error("Import Error", f"cannot import: {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            sys.modules.pop(spec.name, None)
            raise _error("Python Error", f"loading {path}: {type(exc).__name__}: {exc}") from None
        return module

    def _from_modules(self, spec: Any) -> List[Any]:
        if spec is MISSING or spec is None:
            return []
        items = list(spec.data) if isinstance(spec, V.Block) else [spec]
        out = []
        for item in items:
            text = V.to_string(item).strip()
            if not text:
                continue
            if text in self.loaded:
                out.append(self.loaded[text])
            else:
                out.append(self.import_module(text))
        return out

    def resolve(self, symbol: V.Value, from_spec: Any = MISSING) -> Any:
        """Resolve a ``foreign`` symbol to a Python object."""
        if isinstance(symbol, V.PythonObject):
            return symbol.data
        name = symbol_name(symbol)
        modules = self._from_modules(from_spec)
        if modules:
            for module in modules:
                if hasattr(module, name):
                    return getattr(module, name)
            raise _error("Python Error", f"cannot find '{name}' in the given library")
        if name in self.loaded and "." not in name:
            return self.loaded[name]
        if "." in name:
            parts = name.split(".")
            root = parts[0]
            if root in self.loaded:
                obj = self.loaded[root]
                tail = parts[1:]
            else:
                # One clear error for a disallowed root instead of a
                # confusing "cannot import: bpy.ops.foo".
                if not self.allowed(root):
                    self.import_module(root)
                for index in range(len(parts), 0, -1):
                    modname = ".".join(parts[:index])
                    try:
                        obj = self.import_module(modname)
                    except ArturoError:
                        if index == 1:
                            raise
                        continue
                    tail = parts[index:]
                    break
            for part in tail:
                try:
                    obj = getattr(obj, part)
                except AttributeError:
                    raise _error("Python Error",
                                 f"cannot find '{part}' in '{name}'") from None
            return obj
        for module in reversed(list(self.loaded.values())):
            if hasattr(module, name):
                return getattr(module, name)
        if hasattr(_py_builtins, name):
            return getattr(_py_builtins, name)
        raise _error("Python Error",
                     f"cannot resolve '{name}': use a dotted path "
                     f"(foreign \"math.sqrt\" ...) or import.library first")

    def invoke(self, target: Any, args: Sequence[Any], kwargs: Optional[dict] = None) -> Any:
        """Call a Python target, honouring a host thread dispatcher."""
        kwargs = dict(kwargs or {})
        if self.dispatch is not None:
            return self.dispatch(target, tuple(args), kwargs)
        return target(*args, **kwargs)


def state_of(ev) -> NativeState:
    state = getattr(ev.ctx, "native", None)
    if state is None:
        state = NativeState()
        ev.ctx.native = state
    return state


def public_functions(module: Any) -> Dict[str, Callable]:
    """Public functions defined *by* a loaded library (not its imports).

    Only plain functions are bound automatically.  Classes and callable
    instances are deliberately left alone: they have no obvious Arturo
    mapping and belong in an explicit ``foreign`` declaration instead.
    """
    out: Dict[str, Callable] = {}
    for name, obj in vars(module).items():
        if name.startswith("_") or not callable(obj):
            continue
        if inspect.isfunction(obj):
            if getattr(obj, "__module__", None) != module.__name__:
                continue
        elif inspect.isbuiltin(obj):
            if getattr(obj, "__module__", None) not in (None, module.__name__):
                continue
        else:
            continue
        out[name] = obj
    return out


# ---------------------------------------------------------------------------
# `foreign`
# ---------------------------------------------------------------------------
#: Python annotations -> Arturo type names, used by signature inference.
_ANNOTATION_TYPES = {
    int: ":integer", float: ":floating", str: ":string", bool: ":logical",
    list: ":block", tuple: ":block", dict: ":dictionary", bytes: ":binary",
}


def _annotation_type(annotation: Any) -> str:
    if annotation is inspect.Parameter.empty or annotation is inspect.Signature.empty:
        return ":any"
    base = getattr(annotation, "__origin__", None) or annotation
    if isinstance(base, str):
        for py_name, arturo_name in (("int", ":integer"), ("float", ":floating"),
                                     ("str", ":string"), ("bool", ":logical"),
                                     ("list", ":block"), ("dict", ":dictionary")):
            if py_name in base.lower():
                return arturo_name
        return ":any"
    return _ANNOTATION_TYPES.get(base, ":any")


def infer_foreign_signature(fn: Callable) -> Tuple[List[Tuple[str, str]], str]:
    """Best-effort ``[name :type] :return`` from ``inspect.signature``.

    Required positional parameters become Arturo parameters; everything with
    a default (and every keyword-only / variadic parameter) stays available
    through ``.kwargs:``.  C extensions without a signature ask the caller to
    write an explicit ``foreign`` declaration instead of guessing.
    """
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        name = getattr(fn, "__name__", repr(fn))
        raise _error("Type Error",
                     f"cannot infer the signature of '{name}'; declare it with "
                     '`foreign "path" [params] :return`') from None
    params: List[Tuple[str, str]] = []
    for param in sig.parameters.values():
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD):
            if param.default is not inspect.Parameter.empty:
                break
            params.append((param.name, _annotation_type(param.annotation)))
        else:
            break
    return params, _annotation_type(sig.return_annotation)


def make_module_word(ev, state: "NativeState", module_name: str,
                     py_name: str, word: str, target: Callable) -> V.Function:
    """Bind one attribute of an imported Python module with an inferred
    signature.  This is the `.only:` / `.as:` form of `import.library`."""
    params, ret = infer_foreign_signature(target)
    block = V.Block()
    for pname, kind in params:
        block.data.append(V.Word(pname))
        block.data.append(V.Type(kind.lstrip(":")))
    fn = make_foreign(ev, V.String(f"{module_name}.{py_name}"), block,
                      V.Type(ret.lstrip(":")), word=word)
    # A self-contained, runnable example of the *declaration itself*.
    rename = f" .as:#[{py_name}: '{word}]" if word != py_name else ""
    fn.doc["example"] = [
        f"import.only:['{py_name}]{rename} .library \"{module_name}\"!\n"
        f"print {word}" + (" 1" * len(params))]
    return fn


def make_foreign(ev, symbol: V.Value, params: V.Value, ret: V.Value,
                 from_spec: Any = MISSING, word: Optional[str] = None) -> V.Function:
    state = state_of(ev)
    target = state.resolve(symbol, from_spec)
    specs, variadic = param_specs(params)
    returns = return_spec(ret)
    arity = len(specs)
    callable_target = callable(target)
    if not callable_target and arity:
        raise _error("Type Error",
                     "foreign: a non-callable symbol needs an empty parameter block")

    name = symbol_name(symbol) or "<python>"
    description = f"call native Python function '{name}'"
    target_doc = arturo_doc(target) if callable_target else {}
    example = list(target_doc.get("example") or [])

    def impl(evaluator, args):
        if variadic:
            if len(args) < arity:
                raise _error("Value Error", f"Not enough parameters\nCannot perform: {name}")
        elif len(args) != arity:
            raise _error("Value Error", f"Not enough parameters\nCannot perform: {name}")
        py_args = [to_python(arg, types) for arg, (_, types) in zip(args, specs)]
        py_args.extend(to_python(arg) for arg in args[len(specs):])
        kwargs_value = _py._attr(evaluator, "kwargs", MISSING)
        kwargs = {}
        if kwargs_value is not MISSING and kwargs_value is not None:
            if not isinstance(kwargs_value, V.Dictionary):
                raise _error("Type Error", "foreign .kwargs: expects a :dictionary")
            kwargs = {key: to_python(value) for key, value in kwargs_value.data.items()}
        try:
            if not callable_target:
                result = target
            else:
                result = state.invoke(target, py_args, kwargs)
        except ArturoError:
            raise
        except TypeError as exc:
            raise _error("Type Error", f"{name}: {exc}") from None
        except (KeyError, IndexError, ValueError, OSError) as exc:
            raise _error("Python Error", f"{type(exc).__name__}: {exc}") from None
        except Exception as exc:
            raise _error("Python Error", f"{type(exc).__name__}: {exc}") from None
        return to_arturo(result, returns)

    fn = V.Function(name=word or name,
                    params=[V.Word(pname) for pname, _ in specs],
                    arity=arity,
                    impl=impl,
                    attrs={"kwargs"})
    fn.param_types = {pname: list(types) for pname, types in specs}
    if not fn.param_types:
        fn.param_types = {}
    signature = " ".join(
        f"{pname} {types[0]}" for pname, types in specs) or ""
    # A generated example must be runnable Arturo source: a dotted Python
    # path is not a valid Arturo word (`math.sqrt` lexes as word + attribute),
    # so bind it to a plain local name first.
    declaration = (f"f: foreign \"{name}\" [{signature}] {returns}"
                   if name else f"f: foreign [...] {returns}")
    call = "f " + " ".join("1" for _ in specs)
    examples = example or [declaration + "\nprint " + call.strip()]
    options = list(target_doc.get("options") or [])
    options.append({"name": "kwargs", "types": [":dictionary"],
                    "description": "pass Python keyword arguments"})
    generated_doc = dict(target_doc)
    generated_doc["options"] = options
    decorate_generated(fn, generated_doc,
                        description=target_doc.get("description") or description,
                        example=examples,
                        returns=[returns])
    return fn


# ---------------------------------------------------------------------------
# `callback`
# ---------------------------------------------------------------------------
def make_callback(ev, params: V.Value, ret: V.Value, action: V.Value) -> V.PythonObject:
    specs, _ = param_specs(params)
    returns = return_spec(ret)
    arity = len(specs)
    function: Optional[V.Function] = None
    if isinstance(action, V.Function):
        function = action
    elif isinstance(action, (V.Literal, V.String, V.Word, V.SymbolLiteral)):
        name = action.data
        found = ev.ctx.syms.get(name)
        if not isinstance(found, V.Function):
            found = ev.ctx.library.lookup(name)
        if not isinstance(found, V.Function):
            raise _error("Name Error", f"Identifier not found: {name}")
        function = found
    elif isinstance(action, (V.Block, V.Inline)):
        function = V.Function(name="<callback>",
                              params=[V.Word(pname) for pname, _ in specs],
                              arity=arity, body=action)
    else:
        raise _error("Type Error",
                     f"callback expects a :function, a literal or a :block, got :{action.kind}")

    def python_callback(*py_args, **py_kwargs):
        art_args = [to_arturo(value) for value in py_args]
        for key, value in py_kwargs.items():
            # keyword arguments arrive as named values in a trailing dictionary
            art_args.append(V.Dictionary({key: to_arturo(value)}))
        try:
            result = ev.call(function, art_args, name="<callback>")
        except ArturoError:
            raise
        except Exception as exc:
            raise _error("Python Error", f"{type(exc).__name__}: {exc}") from None
        return to_python_result(result, returns)

    python_callback.__name__ = getattr(function, "name", "<callback>")
    return V.PythonObject(python_callback)


# ---------------------------------------------------------------------------
# `import.library`
# ---------------------------------------------------------------------------
def _looks_like_path(name: str) -> bool:
    if os.path.isabs(name) or name.startswith("~"):
        return True
    if name.startswith(".") or name.endswith(".py"):
        return True
    if os.sep in name or "/" in name or "\\" in name:
        return True
    if os.path.isdir(name) or os.path.isfile(name):
        return True
    return False


def _find_in_lib(name: str) -> Optional[str]:
    for directory in library_dirs():
        for candidate in (os.path.join(directory, name + ".py"),
                          os.path.join(directory, name, "__init__.py")):
            if os.path.isfile(candidate):
                return candidate
    return None


def make_library_function(fn: Callable, word: str) -> V.Function:
    """Bind a plain Python function from a library/startup file as a word."""
    spec = _py.build_spec(fn, name=word)
    function = _py._make_function(spec, fn)
    doc = arturo_doc(fn)
    description = doc.get("description") or f"call Python function '{fn.__name__}'"
    decorate_generated(function, doc,
                        description=description,
                        returns=doc.get("returns") or function.doc.get("returns") or [":any"])
    return function


def _normalise_names(value: Any) -> List[str]:
    if value is MISSING or value is None:
        return []
    items = list(value.data) if isinstance(value, (V.Block, V.Inline)) else [value]
    return [V.to_string(item) for item in items]


def _normalise_mapping(value: Any) -> Dict[str, str]:
    if value is MISSING or value is None or not isinstance(value, V.Dictionary):
        return {}
    return {str(key): V.to_string(item) for key, item in value.data.items()}


def import_library(ev, target: V.Value, *, lean: bool = False,
                   only: Any = MISSING, as_: Any = MISSING,
                   force: bool = False) -> V.Value:
    """``import.library 'name`` / ``import.library "/path/to/lib.py"``.

    A bare name is looked up in ``~/.arturo/lib`` (and ``ARTURO_PATH``), then
    as a Python module name.  A path loads exactly that ``.py`` file or
    package folder.  Standard-library modules only populate the ``foreign``
    lookup table; a user library also binds its public functions as words.
    """
    state = state_of(ev)
    name = V.to_string(target).strip()
    if not name:
        raise _error("Import Error", "import.library needs a library name or path")

    selected_names = _normalise_names(only)
    selected = set(selected_names)
    mapping = _normalise_mapping(as_)
    from_module = False
    if _looks_like_path(name):
        path = os.path.expanduser(name)
        if os.path.isdir(path):
            root = path
        elif os.path.isfile(path):
            root = path
        else:
            raise _error("Import Error", f"cannot import: {name}")
        key = os.path.splitext(os.path.basename(root.rstrip(os.sep)))[0]
        module = state.load_path(root, name=f"_pyart_lib_{key}")
        state.loaded[key] = module
        words = public_functions(module)
    else:
        found = _find_in_lib(name)
        if found:
            module = state.load_path(found, name=f"_pyart_lib_{name}")
            state.loaded[name] = module
            words = public_functions(module)
        else:
            module = state.import_module(name)
            state.loaded[name] = module
            # Bare import: a Python module is only a namespace for `foreign`.
            # `.only:` / `.as:` explicitly *select* words from it, with the
            # signature inferred from the Python callable itself.
            wanted = selected_names or list(mapping)
            words = {}
            for py_name in wanted:
                obj = getattr(module, py_name, MISSING)
                if obj is MISSING or not callable(obj):
                    raise _error("Import Error",
                                 f"cannot find callable '{py_name}' in '{name}'")
                words[py_name] = obj
            from_module = bool(words)

    result: Dict[str, V.Value] = {}
    for py_name, obj in words.items():
        word = mapping.get(py_name, py_name)
        if selected and py_name not in selected and word not in selected:
            continue
        if not lean and not force:
            if ev.ctx.library.has(word) or word in ev.ctx.syms:
                raise _error("Import Error",
                             f"word '{word}' already exists; use import.force or import.as:")
        try:
            function = (make_module_word(ev, state, name, py_name, word, obj)
                        if from_module else make_library_function(obj, word))
        except ArturoError:
            raise
        except (TypeError, ValueError) as exc:
            raise _error("Import Error",
                         f"cannot expose '{py_name}' as '{word}': {exc}") from None
        if lean:
            result[word] = function
        else:
            ev.ctx.library.register_value(word, function)
            # `.force` must also beat a live symbol: the evaluator resolves
            # ctx.syms before the library, so registering there alone would
            # leave the old value shadowing the imported word.
            if force and word in ev.ctx.syms:
                ev.ctx.set(word, function)
    return V.Dictionary(result) if lean else V.NULL


# ---------------------------------------------------------------------------
# Startup files
# ---------------------------------------------------------------------------
def load_startup_file(interp, path: str, *, force: bool = False) -> int:
    """Load ``~/.arturo/repl.py``: public Python functions become REPL words."""
    state = state_of(interp.evaluator)
    module = state.load_path(path, name="_pyart_repl_startup")
    ev = interp.evaluator
    count = 0
    for py_name, obj in public_functions(module).items():
        if not force and (ev.ctx.library.has(py_name) or py_name in ev.ctx.syms):
            raise _error("Import Error",
                         f"word '{py_name}' already exists in repl.py")
        ev.ctx.library.register_value(py_name, make_library_function(obj, py_name))
        count += 1
    return count
