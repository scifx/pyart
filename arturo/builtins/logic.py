"""
logic.py - Logic.nim port (upstream Arturo standard library).

Upstream source : `src/library/Logic.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/logic
Tracking        : docs/ARTURO_PORT_PLAN.md
"""
from __future__ import annotations

import math
import re as _re
from fractions import Fraction
from typing import Dict, List

from .. import values as V
from ..py import pyword
from .. import reflection as R
from ..evaluator import ArturoError, BreakSignal, ContinueSignal, ReturnSignal
from ..signatures import SIGNATURES
from . import *
from . import inplace, is_plain_num
from . import (VOID, attr, attr_true, builtin, collection_size, compare,
               fail, impl, is_num, num_result, print_value, seq_of, to_float,
               to_int, to_number, write_out)
@impl("and?")
def _and_q(ev, args):
    maybe = False
    for arg in args:
        value = _truth3(ev.do_block(arg) if isinstance(arg, V.Block) else arg)
        if value is False:
            return V.Logical(False)
        if value == "maybe":
            maybe = True
    return V.Logical("maybe") if maybe else V.Logical(True)

@impl("or?")
def _or_q(ev, args):
    maybe = False
    for arg in args:
        value = _truth3(ev.do_block(arg) if isinstance(arg, V.Block) else arg)
        if value is True:
            return V.Logical(True)
        if value == "maybe":
            maybe = True
    return V.Logical("maybe") if maybe else V.Logical(False)

@impl("not?")
def _not_q(ev, args):
    value = args[0]
    if isinstance(value, V.Block):
        value = ev.do_block(value)
    truth = _truth3(value)
    if truth == "maybe":
        return V.Logical("maybe")
    return V.Logical(not truth)

@impl("nor?")
def _nor_q(ev, args):
    return V.Logical(not (V.is_true(args[0]) or V.is_true(args[1])))

@impl("xnor?")
def _xnor_q(ev, args):
    return V.Logical(V.is_true(args[0]) == V.is_true(args[1]))

@builtin("any?", arity=1)
def _any_q(ev, args):
    block = args[0]
    if not isinstance(block, V.Block):
        return V.Logical(V.is_true(block))
    for item in block.data:
        value = ev.do_block(item) if isinstance(item, V.Block) else item
        if value.kind == "logical" and value.data is True:
            return V.Logical(True)
    return V.Logical(False)

@builtin("all?", arity=1)
def _all_q(ev, args):
    block = args[0]
    if not isinstance(block, V.Block):
        return V.Logical(V.is_true(block))
    for item in block.data:
        value = ev.do_block(item) if isinstance(item, V.Block) else item
        if not (value.kind == "logical" and value.data is True):
            return V.Logical(False)
    return V.Logical(True)

@builtin("xor?", arity=2)
def _xor_q(ev, args):
    left, right = _truth3(args[0]), _truth3(args[1])
    if left == "maybe" or right == "maybe":
        return V.Logical("maybe")
    return V.Logical(left != right)

@builtin("nand?", arity=2)
def _nand_q(ev, args):
    left, right = _truth3(args[0]), _truth3(args[1])
    if left is False or right is False:
        return V.Logical(True)
    if left == "maybe" or right == "maybe":
        return V.Logical("maybe")
    return V.Logical(False)

@impl("true?")
def _true_q(ev, args):
    v = args[0]
    return V.Logical(v.kind == "logical" and v.data is True)

@impl("false?")
def _false_q(ev, args):
    v = args[0]
    return V.Logical(v.kind == "logical" and v.data is False)


def _truth3(v):
    """Three-valued truth: ``True`` / ``False`` / ``"maybe"``."""
    if v.kind == "logical" and v.data == "maybe":
        return "maybe"
    return V.is_true(v)


@pyword(name="none?")
def none_q(ev: "Evaluator", x: V.Value) -> V.Value:
    """check whether none of the items match (inverse of `any?`)"""
    result = _any_q(ev, [x])
    return V.Logical(not V.is_true(result))
