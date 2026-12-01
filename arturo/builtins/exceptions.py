"""
exceptions.py - Exceptions.nim port (upstream Arturo standard library).

Upstream source : `src/library/Exceptions.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/exceptions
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
@impl("try")
def _try(ev, args):
    try:
        value = ev.do_block(args[0])
        return value if value is not V.VOID else V.NULL
    except ArturoError as err:
        return err.to_value()
    except (BreakSignal, ContinueSignal, ReturnSignal):
        raise
    except ZeroDivisionError:
        return ArturoError("Arithmetic Error", "Division by zero").to_value()

@impl("throws?")
def _throws(ev, args):
    try:
        ev.do_block(args[0])
        return V.Logical(False)
    except ArturoError:
        return V.Logical(True)

@impl("throw")
def _throw(ev, args):
    value = args[0]
    kind = attr(ev, "as", None)
    if isinstance(value, V.Error):
        raise ArturoError(V.to_string(value.data.get("kind", V.String("User Error"))),
                          V.to_string(value.data.get("message", V.String(""))) )
    raise ArturoError("User Error", V.to_string(value))


@pyword(name="try?")
def try_q(ev: "Evaluator", block: V.Value) -> V.Value:
    """run BLOCK and answer whether it completed without an error"""
    result = _try(ev, [block])
    return V.Logical(not (result.kind == "error"))
