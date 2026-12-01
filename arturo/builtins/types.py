"""
types.py - Types.nim port (upstream Arturo standard library).

Upstream source : `src/library/Types.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/types
Tracking        : docs/ARTURO_PORT_PLAN.md
"""
from __future__ import annotations

import math
import re as _re
from fractions import Fraction
from typing import Dict, List

from .. import values as V
from .. import reflection as R
from ..evaluator import ArturoError, BreakSignal, ContinueSignal, ReturnSignal
from ..signatures import SIGNATURES
from . import *
from . import inplace, is_plain_num
from . import (VOID, attr, attr_true, builtin, collection_size, compare,
               fail, impl, is_num, num_result, print_value, seq_of, to_float,
               to_int, to_number, write_out)

from .core import convert, convert_elementwise, make_function
@impl("type")
def _type(ev, args):
    return V.Type(_type_name(args[0]))

@impl("type?")
def _type_q(ev, args):
    # upstream: `type? x` - true when x is itself a :type value
    return V.Logical(args[0].kind == "type")

@impl("is?")
def _is(ev, args):
    expected, value = args
    name = expected.data if isinstance(expected, V.Type) else V.to_string(expected)
    return V.Logical(_type_name(value) == name)

@impl("to")
def _to(ev, args):
    target, value = args
    if isinstance(target, V.Type):
        name = target.data
    elif isinstance(target, V.Block) and target.data and all(isinstance(t, V.Type) for t in target.data):
        return convert_elementwise(ev, target, value)
    else:
        name = V.to_string(target)
    return convert(ev, name, value)

@builtin("define", arity=2)
def _define(ev, args):
    """`define :person [name surname]` - register a user type (prototype)."""
    target, prototype = args
    name = target.data if isinstance(target, V.Type) else V.to_string(target)
    fields: List[str] = []
    methods: Dict[str, V.Value] = {}
    defaults: Dict[str, V.Value] = {}

    if isinstance(prototype, V.Block):
        if not any(isinstance(item, V.Label) for item in prototype.data):
            # ``define :person [name surname]`` sugar: a block with no
            # labels is a list of fields (upstream generates an implicit
            # constructor; pyart's positional init covers the same)
            fields = [item.data for item in prototype.data
                      if isinstance(item, (V.Word, V.Literal, V.Type))]
        else:
            # otherwise the block is *evaluated* as a dictionary (upstream's
            # execDictionary): values are arbitrary expressions - e.g.
            # ``compare: sortable 'age`` - not just method definitions
            from .collections import _dictionary

            defs = _dictionary(ev, [prototype]).data
            for key, value in defs.items():
                if isinstance(value, V.Function):
                    methods[key] = value
                else:
                    fields.append(key)
                    defaults[key] = value
    elif isinstance(prototype, V.Dictionary):
        for key, value in prototype.data.items():
            if isinstance(value, V.Function):
                methods[key] = value
            else:
                fields.append(key)
                defaults[key] = value
    ev.ctx.library.register_type(name, {"fields": fields, "methods": methods,
                                        "defaults": defaults,
                                        "prototype": prototype})
    return V.Type(name)

@impl("is")
def _is_derivative(ev, args):
    target, prototype = args
    name = target.data if isinstance(target, V.Type) else V.to_string(target)
    fields = prototype.data if isinstance(prototype, V.Block) else list(prototype.data.keys())
    ev.ctx.library.register_type(name, {"fields": [V.to_string(f) for f in fields],
                                        "prototype": prototype})
    return V.Type(name)

_PREDICATES = {
    "null?": ("null",), "logical?": ("logical",),
    "floating?": ("floating",), "string?": ("string",), "char?": ("char",),
    "block?": ("block", "inline"), "dictionary?": ("dictionary",),
    "object?": ("object",), "function?": ("function",), "word?": ("word",),
    "literal?": ("literal",), "path?": ("path", "pathliteral"),
    "attribute?": ("attribute",), "binary?": ("binary",), "date?": ("date",),
    "range?": ("range",), "complex?": ("complex",),
    "symbol?": ("symbol",), "regex?": ("regex",), "version?": ("version",),
    "color?": ("color",), "unit?": ("unit",),
    "error?": ("error",), "inline?": ("inline",), "nothing?": ("nothing",),
    "label?": ("label",), "pathLabel?": ("pathlabel",),
    "symbolLiteral?": ("symbolliteral",), "pathLiteral?": ("pathliteral",),
    "attributeLabel?": ("attributelabel",),
}

_I64_MAX = 2**63 - 1

_I64_MIN = -2**63

@impl("integer?")
def _integer_q(ev, args):
    v = args[0]
    if _big_attr_present(ev):
        return V.Logical(v.kind == "integer" and not _int64_fits(v.data))
    return V.Logical(v.kind == "integer")

@impl("rational?")
def _rational_q(ev, args):
    v = args[0]
    if _big_attr_present(ev):
        if v.kind != "rational":
            return V.Logical(False)
        fr = v.data
        return V.Logical(not _int64_fits(fr.numerator) or not _int64_fits(fr.denominator))
    return V.Logical(v.kind == "rational")

@impl("quantity?")
def _quantity_q(ev, args):
    v = args[0]
    if _big_attr_present(ev):
        if v.kind != "quantity" or v.value.kind != "rational":
            return V.Logical(False)
        fr = v.value.data
        return V.Logical(not _int64_fits(fr.numerator) or not _int64_fits(fr.denominator))
    return V.Logical(v.kind == "quantity")

for _name, _kinds in _PREDICATES.items():
    if _name in ("nothing?",):
        continue

    def _pred(ev, args, _kinds=_kinds):
        return V.Logical(args[0].kind in _kinds)

    REGISTRY.setdefault(_name, _pred)

@impl("defined?")
def _defined(ev, args):
    # upstream Types.nim: checks if a given *type* is defined - not whether a
    # symbol exists. A :type argument asks about that builtin/custom type; a
    # String/Literal/Word argument first looks for a builtin value kind of
    # that name, then for a custom type registered with ``define``.
    a = args[0]
    if a.kind == "type":
        name = str(a.data)
        if name.lower() in V.TYPES:
            return V.Logical(True)
        return V.Logical(ev.ctx.library.lookup_type(name) is not None)
    name = a.data if isinstance(a, (V.Literal, V.Word, V.String)) else V.to_string(a)
    lowered = str(name).lower()
    if lowered in V.TYPES:
        return V.Logical(True)
    return V.Logical(ev.ctx.library.lookup_type(str(name)) is not None)

@impl("function?")
def _function_q(ev, args):
    return V.Logical(args[0].kind == "function")


def _type_name(v: V.Value) -> str:
    if v.kind == "object":
        proto = getattr(v, "proto", None)
        name = getattr(proto, "data", None)
        if name:
            return name
    return v.kind


def _build_object(ev, name: str, spec: dict, value: V.Value) -> V.Value:
    """Create an instance of a user type from a block/dictionary of values."""
    fields = spec.get("fields") or []
    methods = spec.get("methods") or {}
    defaults = spec.get("defaults") or {}
    obj = V.Object(proto=V.Type(name))
    # prototype default values are copied into the instance (upstream copies
    # the prototype content into every object)
    for key, value in defaults.items():
        obj.data[key] = value
    # Methods live on the (library-registered) prototype, not in the
    # instance's member table - upstream keeps instances data-only, which is
    # why printing an object never shows its methods. Member lookup falls
    # back to the spec (see collections.get_value).
    if isinstance(value, V.Dictionary):
        ordered = {}
        for field in fields:
            if field in value.data:
                ordered[field] = value.data[field]
        for key, item in value.data.items():
            if key not in ordered:
                ordered[key] = item
        obj.data.update(ordered)
    elif isinstance(value, (V.Block, V.Inline)):
        items = value.data
        # initializer method?
        init = (spec.get("methods") or {}).get("init")
        if isinstance(init, V.Function):
            for key in fields:
                obj.data.setdefault(key, V.NULL)
            previous_this = ev.ctx.this_obj
            ev.ctx.this_obj = obj
            try:
                ev.call(init, list(items), name="init")
            finally:
                ev.ctx.this_obj = previous_this
            return obj
        for i, field in enumerate(fields):
            if i < len(items):
                obj.data[field] = items[i]
            else:
                obj.data.setdefault(field, V.NULL)
    else:
        if fields:
            obj.data[fields[0]] = value
    return obj


def _int64_fits(n: int) -> bool:
    return _I64_MIN <= n <= _I64_MAX


def _big_attr_present(ev):
    from . import attr_present, MISSING
    return attr_present(ev, "big") is not MISSING


@builtin("sortable", arity=1)
def _sortable(ev, args):
    """Port of upstream's ``sortable 'field`` (Types.nim): create a ``compare``
    method that orders objects by the given field - the same comparison body
    upstream generates (``1`` / ``0`` / ``neg 1``)."""
    from .. import parser as P
    from .core import make_function

    field = args[0]
    name = field.data if isinstance(field, (V.Literal, V.Word, V.String)) else V.to_string(field)
    body = P.parse(
        f"if this\\{name} > that\\{name} [return 1]\n"
        f"if this\\{name} = that\\{name} [return 0]\n"
        f"return neg 1\n"
    )
    return make_function(ev, V.Block([V.Word("that")]), body,
                         name="compare", method=True)


@builtin("constructor", arity=1)
def _constructor(ev, args):
    """Port of upstream's ``constructor [nick :string]`` (Types.nim): generate
    an implicit constructor method assigning every parameter to a member of
    the same name (``\\nick: nick`` ...). Upstream returns nothing when the
    parameter list is not made of words/literals/strings/types; pyart raises a
    clear error instead of silently registering no constructor."""
    from .. import parser as P
    from .core import make_function

    arg = args[0]
    if isinstance(arg, V.Literal):
        items = [arg]
    elif isinstance(arg, V.Block):
        items = list(arg.data)
    else:
        fail("constructor expects a block of parameters", "Type Error")
    if not all(isinstance(i, (V.Word, V.Literal, V.String, V.Type)) for i in items):
        fail("cannot generate constructor from given parameters", "Value Error")
    lines = []
    for i in items:
        if isinstance(i, V.Type):
            continue
        p = i.data
        lines.append(f"\\{p}: {p}")
    body = P.parse("\n".join(lines) + ("\n" if lines else ""))
    return make_function(ev, V.Block(list(items)), body,
                         name="init", method=True)
