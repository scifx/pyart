"""
comparison.py - Comparison.nim port (upstream Arturo standard library).

Upstream source : `src/library/Comparison.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/comparison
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
@impl("equal?")
def _equal(ev, args):
    a, b = args
    if a.kind == b.kind:
        if a.kind in ("integer", "string", "logical", "char"):
            return V.TRUE if a.data == b.data else V.FALSE
    return V.Logical(V.same_value(a, b))

@impl("notEqual?")
def _not_equal(ev, args):
    return V.Logical(not V.same_value(args[0], args[1]))

@impl("same?")
def _same(ev, args):
    a, b = args
    # ``same?`` is stricter than ``=``: ``same? 1 1.0`` is false
    if a is b:
        return V.Logical(True)
    if a.kind != b.kind and not {a.kind, b.kind} <= {"block", "inline"}:
        return V.Logical(False)
    return V.Logical(V.same_value(a, b))

@impl("less?")
def _less(ev, args):
    return V.Logical(compare(args[0], args[1], ev=ev) < 0)

@impl("lessOrEqual?")
def _less_eq(ev, args):
    return V.Logical(compare(args[0], args[1], ev=ev) <= 0)

@impl("greater?")
def _greater(ev, args):
    return V.Logical(compare(args[0], args[1], ev=ev) > 0)

@impl("greaterOrEqual?")
def _greater_eq(ev, args):
    return V.Logical(compare(args[0], args[1], ev=ev) >= 0)

@impl("between?")
def _between(ev, args):
    x, a, b = args
    return V.Logical(compare(x, a, ev=ev) >= 0 and compare(x, b, ev=ev) <= 0)

@builtin("compare", arity=2)
def _compare(ev, args):
    from . import compare

    return V.Integer(compare(args[0], args[1], ev=ev))
