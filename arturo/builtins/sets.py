"""
sets.py - Sets.nim port (upstream Arturo standard library).

Upstream source : `src/library/Sets.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/sets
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

from .collections import _dedupe
@impl("union")
def _union(ev, args):
    target, setter = inplace(ev, args[0])
    a, b = _set_of(target), _set_of(args[1])
    result = V.Block(_dedupe(list(a) + list(b)))
    if setter:
        setter(result)
    return result

@impl("intersection")
def _intersection(ev, args):
    target, setter = inplace(ev, args[0])
    a, b = _set_of(target), _set_of(args[1])
    keys = _key_set(a)
    result = None
    if keys is not None:
        try:
            result = V.Block([y for y in b if V.eq_key(y) in keys])
        except TypeError:
            result = None
    if result is None:
        # the intersection keeps the order of the second collection
        result = V.Block([y for y in b if any(V.same_value(y, x) for x in a)])
    if setter:
        setter(result)
    return result

@impl("difference")
def _difference(ev, args):
    target, setter = inplace(ev, args[0])
    a, b = _set_of(target), _set_of(args[1])
    symmetric = attr_true(ev, "symmetric")
    keys = _key_set(b)
    if keys is not None:
        try:
            left = [x for x in a if V.eq_key(x) not in keys]
        except TypeError:
            left = None
    else:
        left = None
    if left is None:
        left = [x for x in a if not any(V.same_value(x, y) for y in b)]
    if not symmetric:
        result = V.Block(left)
        if setter:
            setter(result)
        return result
    rkeys = _key_set(a)
    if rkeys is not None:
        try:
            right = [y for y in b if V.eq_key(y) not in rkeys]
        except TypeError:
            right = None
    else:
        right = None
    if right is None:
        right = [y for y in b if not any(V.same_value(y, x) for x in a)]
    result = V.Block(left + right)
    if setter:
        setter(result)
    return result

@impl("powerset")
def _powerset(ev, args):
    items = _set_of(args[0])
    result: List[V.Value] = []
    n = len(items)
    for mask in range(1 << n):
        result.append(V.Block([items[i] for i in range(n) if mask & (1 << i)]))
    return V.Block(result)

@impl("subset?")
def _subset(ev, args):
    a, b = _set_of(args[0]), _set_of(args[1])
    keys = _key_set(b)
    inside = None
    if keys is not None:
        try:
            inside = all(V.eq_key(x) in keys for x in a)
        except TypeError:
            inside = None
    if inside is None:
        inside = all(any(V.same_value(x, y) for y in b) for x in a)
    if inside and attr_true(ev, "proper"):
        return V.Logical(len(a) < len(b))
    return V.Logical(inside)

@impl("superset?")
def _superset(ev, args):
    result = _subset(ev, [args[1], args[0]])
    if attr_true(ev, "proper"):
        return V.Logical(V.is_true(result) and
                         len(_set_of(args[0])) > len(_set_of(args[1])))
    return result

@impl("disjoint?")
def _disjoint(ev, args):
    a, b = _set_of(args[0]), _set_of(args[1])
    return V.Logical(not any(any(V.same_value(x, y) for y in b) for x in a))

@impl("intersect?")
def _intersect_q(ev, args):
    # documented semantics: true when the sets share at least one element
    # (upstream's own code returns always-true; its example/description disagree)
    a, b = _set_of(args[0]), _set_of(args[1])
    return V.Logical(any(any(V.same_value(x, y) for y in b) for x in a))


def _key_set(items) -> Optional[set]:
    """Hashable key set for ``items``, or ``None`` when a value cannot be keyed."""
    keys = set()
    try:
        for item in items:
            keys.add(V.eq_key(item))
    except TypeError:
        return None
    return keys


def _set_of(value: V.Value) -> List[V.Value]:
    items = value.data if isinstance(value, V.Block) else list(seq_of(value))
    return _dedupe(items)
