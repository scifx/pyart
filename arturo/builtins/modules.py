"""
modules.py - port of upstream's ``module`` and ``export`` (Core.nim).

Upstream source : `src/library/Core.nim` (``module``, ``export``)
Documentation   : https://arturo-lang.io/documentation/language (Modules)

An Arturo *module* is a singleton object created from a block or dictionary
of definitions. Methods created with ``method`` and marked ``.public``
(or all methods, with ``export.all``) are re-exported into the caller's
scope by ``export``. Private methods stay inside the module.

pyart represents the module as an ordinary Object with a registered
prototype spec, so member lookup, ``this`` binding and the callable-path
optimization all keep working. Upstream special-cases the Module value
kind (e.g. ``<module>`` printing); that divergence is deliberate and
tracked in PROGRESS.md.
"""
from __future__ import annotations

import itertools
from typing import Dict, List

from .. import values as V
from . import (attr, attr_true, builtin, fail)
from .collections import _dictionary
from .types import _build_object

_module_counter = itertools.count(1)


@builtin("module", arity=1, attrs=["with"])
def _module(ev, args):
    value, = args
    init_using = attr(ev, "with", None)
    init_args: List[V.Value] = []
    if init_using is not None:
        if isinstance(init_using, V.Block):
            init_args = list(init_using.data)
        else:
            init_args = [init_using]

    if isinstance(value, V.Dictionary):
        defs = dict(value.data)
    elif isinstance(value, V.Block):
        if not any(isinstance(item, V.Label) for item in value.data):
            # ``module [name surname]`` sugar: a block with no labels is a
            # list of fields (upstream's generated-constructor case)
            fields = [item.data for item in value.data
                      if isinstance(item, (V.Word, V.Literal, V.Type))]
            name = f"module_{next(_module_counter)}"
            spec = {"fields": fields, "methods": {}, "prototype": value}
            ev.ctx.library.register_type(name, spec)
            return _build_object(ev, name, spec, V.Block(init_args))
        defs = _dictionary(ev, [value]).data
    else:
        fail("module contents must be a block or dictionary", "Type Error")

    fields: List[str] = []
    methods: Dict[str, V.Value] = {}
    for key, item in defs.items():
        if isinstance(item, V.Function):
            methods[key] = item
        else:
            fields.append(key)

    name = f"module_{next(_module_counter)}"
    spec = {"fields": fields, "methods": methods, "prototype": value}
    ev.ctx.library.register_type(name, spec)
    return _build_object(ev, name, spec, V.Block(init_args))


def _make_wrapper(name: str, meth: V.Function, singleton: V.Object) -> V.Function:
    def _impl(ev, args, _meth=meth, _singleton=singleton):
        prev = ev.ctx.this_obj
        ev.ctx.this_obj = _singleton
        try:
            return ev.call(_meth, list(args), name=name)
        finally:
            ev.ctx.this_obj = prev

    fn = V.Function(name=name, params=list(meth.params), arity=meth.arity,
                    impl=_impl)
    fn.is_method = False
    fn.doc = getattr(meth, "doc", {})
    return fn


@builtin("export", arity=1, attrs=["all"])
def _export(ev, args):
    value, = args
    export_all = attr_true(ev, "all")

    if value.kind == "dictionary":
        # upstream: a plain dictionary is exported member-by-member,
        # regardless of public/private markers
        for key, item in value.data.items():
            ev.ctx.set(key, item)
        return V.NOTHING

    if value.kind != "object":
        fail("export expects a module, object or dictionary", "Type Error")

    proto = getattr(value, "proto", None)
    pname = getattr(proto, "data", None) if proto is not None else None
    spec = ev.ctx.library.lookup_type(pname) if pname else None
    methods = (spec or {}).get("methods") or {}

    # instance-level members that are functions also count (upstream walks
    # the singleton's member table)
    for key, item in value.data.items():
        if isinstance(item, V.Function):
            methods = dict(methods)
            methods.setdefault(key, item)

    for key, meth in methods.items():
        if not isinstance(meth, V.Function):
            continue
        if not (export_all or getattr(meth, "is_public", False)):
            continue
        ev.ctx.set(key, _make_wrapper(key, meth, value))
    return V.NOTHING
