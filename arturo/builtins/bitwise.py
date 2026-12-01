"""
bitwise.py - Bitwise.nim port (upstream Arturo standard library).

Upstream source : `src/library/Bitwise.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/bitwise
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
@impl("and")
def _and(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: x & y, lambda x, y: x and y)

@impl("or")
def _or(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: x | y, lambda x, y: x or y)

@impl("not")
def _not(ev, args):
    value = args[0]
    if value.kind == "integer":
        return V.Integer(~value.data)
    return V.Logical(not V.is_true(value))

@impl("xor")
def _xor(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: x ^ y, lambda x, y: x != y)

@impl("nand")
def _nand(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: ~(x & y), lambda x, y: not (x and y))

@impl("nor")
def _nor(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: ~(x | y), lambda x, y: not (x or y))

@impl("xnor")
def _xnor(ev, args):
    return _bitwise_binary(ev, args, lambda x, y: ~(x ^ y), lambda x, y: x == y)

@builtin("shl", arity=2)
def _shl(ev, args):
    a, setter = inplace(ev, args[0])
    result = V.Integer(to_int(a) << to_int(args[1]))
    if setter:
        setter(result)
    return result

@builtin("shr", arity=2)
def _shr(ev, args):
    a, setter = inplace(ev, args[0])
    result = V.Integer(to_int(a) >> to_int(args[1]))
    if setter:
        setter(result)
    return result


def _bitwise_binary(ev, args, fn_int, fn_bool):
    a, b = args
    if a.kind == "integer" and b.kind == "integer":
        return V.Integer(fn_int(a.data, b.data))
    return V.Logical(fn_bool(V.is_true(a), V.is_true(b)))
