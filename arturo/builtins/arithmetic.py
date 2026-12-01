"""
arithmetic.py - Arithmetic.nim port (upstream Arturo standard library).

Upstream source : `src/library/Arithmetic.nim` (arturo-lang/arturo, revision
``c39990de95b7bdc0b99ad58bc072bafa33b9f43f``).
Documentation   : https://arturo-lang.io/documentation/library/arithmetic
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
_inplace = inplace

@impl("add")
def _add(ev, args):
    a = args[0]
    b = args[1]
    if a.kind == "integer" and b.kind == "integer":
        return V.Integer(a.data + b.data)
    a, setter = _inplace(ev, a)
    result = _add_values(a, b)
    if setter:
        setter(result)
    return result

@builtin("inc", arity=1)
def _inc_value(ev, args):
    """``inc`` on a non-literal simply returns the incremented value."""
    value = args[0]
    current, setter = _inplace(ev, value)
    result = _add_values(current, V.Integer(1))
    if setter:
        setter(result)
    return result

@builtin("dec", arity=1)
def _dec_value(ev, args):
    value = args[0]
    current, setter = _inplace(ev, value)
    result = _sub_values(current, V.Integer(1))
    if setter:
        setter(result)
    return result

@impl("inc")
def _inc(ev, args):
    a, setter = _inplace(ev, args[0])
    result = _add_values(a, V.Integer(1))
    if setter:
        setter(result)
    return result if not setter else result

@impl("sub")
def _sub(ev, args):
    a = args[0]
    b = args[1]
    if a.kind == "integer" and b.kind == "integer":
        return V.Integer(a.data - b.data)
    a, setter = _inplace(ev, a)
    if is_num(a) and is_num(b):
        result = _num_pair(a, b, "-")
    elif a.kind == "quantity" and b.kind == "quantity":
        from ..quantities import quantity_sub
        result = quantity_sub(a, b)
    elif a.kind == "quantity" and is_plain_num(b):  # quantity left; no :complex
        result = V.Quantity(_num_pair(a.value, b, "-"), a.unit, atoms=a.atoms)
    elif a.kind == "color" and b.kind == "color":
        result = _color_addsub(a, b, subtract=True)
    elif a.kind in ("block", "inline"):
        items = [x for x in a.data if not V.same_value(x, b)]
        result = V.Block(items)
    elif a.kind == "string":
        result = V.String(a.data.replace(V.to_string(b), "", 1))
    else:
        fail(f"cannot subtract {b.kind} from {a.kind}", "Type Error")
    if setter:
        setter(result)
    return result

@impl("dec")
def _dec(ev, args):
    a, setter = _inplace(ev, args[0])
    if is_num(a):
        result = num_result(to_number(a) - 1)
    elif a.kind == "quantity":
        result = _sub_values(a, V.Integer(1))
    else:
        fail(f"cannot decrement {a.kind}", "Type Error")
    if setter:
        setter(result)
    return result

@impl("mul")
def _mul(ev, args):
    a = args[0]
    b = args[1]
    if a.kind == "integer" and b.kind == "integer":
        return V.Integer(a.data * b.data)
    a, setter = _inplace(ev, a)
    if is_num(a) and is_num(b):
        result = _num_pair(a, b, "*")
    elif is_plain_num(a) and b.kind == "quantity":  # like upstream; no :complex
        result = V.Quantity(_num_pair(a, b.value, "*"), b.unit, atoms=b.atoms)
    elif a.kind == "quantity" and b.kind == "quantity":
        from ..quantities import quantity_mul
        result = quantity_mul(a, b)
    elif a.kind in ("string", "block", "inline", "char") and b.kind == "integer":
        if a.kind == "string":
            result = V.String(a.data * b.data)
        elif a.kind == "char":
            result = V.String(a.data * b.data)
        else:
            result = V.Block(a.data * b.data)
    elif a.kind == "quantity" and is_plain_num(b):
        result = V.Quantity(_num_pair(a.value, b, "*"), a.unit, atoms=a.atoms)
    elif a.kind == "logical" and b.kind == "logical":
        result = V.Logical(V.is_true(a) and V.is_true(b))
    else:
        fail(f"cannot multiply {a.kind} by {b.kind}", "Type Error")
    if setter:
        setter(result)
    return result

@impl("div")
def _div(ev, args):
    a, setter = _inplace(ev, args[0])
    result = _div_values(a, args[1])
    if setter:
        setter(result)
    return result

@impl("fdiv")
def _fdiv(ev, args):
    a, setter = _inplace(ev, args[0])
    b = args[1]
    if a.kind == "quantity":
        from ..quantities import quantity_div
        if b.kind == "quantity":
            result = quantity_div(a, b)
        elif is_plain_num(b):
            # exact: upstream keeps the rational value, e.g. `20\`N // 3`
            result = V.Quantity(_num_pair(a.value, b, "/"), a.unit, atoms=a.atoms)
        else:
            fail(f"cannot divide {a.kind} by {b.kind}", "Type Error")
    elif is_num(a) and is_num(b):
        y = to_number(b)
        if y == 0:
            raise ArturoError("Arithmetic Error", "Division by zero")
        if "complex" in (a.kind, b.kind):
            # upstream's fdiv has no :complex case at all -> error
            fail(f"cannot divide {a.kind} by {b.kind}", "Type Error")
        elif "rational" in (a.kind, b.kind):
            # upstream keeps rationals rational (`toRational(y.f)` for floats)
            result = _num_pair(a, b, "/")
        else:
            result = V.Floating(float(to_number(a)) / float(y))
    else:
        fail(f"cannot divide {a.kind} by {b.kind}", "Type Error")
    if setter:
        setter(result)
    return result

@impl("mod")
def _mod(ev, args):
    a, setter = _inplace(ev, args[0])
    result = _mod_values(a, args[1])
    if setter:
        setter(result)
    return result

@impl("divmod")
def _divmod(ev, args):
    a, setter = _inplace(ev, args[0])
    b = args[1]
    if a.kind == "integer" and b.kind == "integer":
        if b.data == 0:
            raise ArturoError("Arithmetic Error", "Division by zero")
        x, y = a.data, b.data
        q = _int_div(x, y)
        result = V.Block([V.Integer(q), V.Integer(x - q * y)])
    else:
        if a.kind == "complex" or b.kind == "complex":
            fail(f"cannot use divmod on {a.kind} and {b.kind}", "Type Error")
        if a.kind == "quantity" or b.kind == "quantity":
            fail(f"cannot use divmod on {a.kind} and {b.kind}", "Type Error")
        result = V.Block([_div_values(a, b), _mod_values(a, b)])
    if setter:
        setter(result)
    return result

@impl("pow")
def _pow(ev, args):
    a, setter = _inplace(ev, args[0])
    b = args[1]
    if a.kind == "quantity" and b.kind in ("integer", "rational"):
        from ..quantities import quantity_pow
        try:
            exponent = int(b.data) if b.kind == "integer" else b.data
            if b.kind == "rational":
                if b.data.denominator != 1:
                    raise ValueError("not integral")
                exponent = b.data.numerator
            if abs(exponent) > 5:
                from ..units import unit_exponent_out_of_range
                unit_exponent_out_of_range(a.unit, int(exponent))
            result = quantity_pow(a, exponent)
        except ValueError:
            fail(f"cannot raise quantity to non-integer power {b.data}", "Value Error")
    elif a.kind == "integer" and b.kind == "integer":
        if b.data >= 0:
            result = V.Integer(a.data ** b.data)
        else:
            result = V.Floating(float(a.data) ** b.data)
    else:
        x, y = to_float(a), to_float(b)
        try:
            result = num_result(x ** y)
            if isinstance(result, V.Integer):
                result = V.Floating(float(x) ** y)
        except (OverflowError, ValueError):
            result = V.Floating(float("nan"))
    if setter:
        setter(result)
    return result

@impl("neg")
def _neg(ev, args):
    a, setter = _inplace(ev, args[0])
    if a.kind == "quantity":
        result = V.Quantity(_neg(ev, [a.value]), a.unit, atoms=a.atoms)
    elif is_num(a):
        result = num_result(-to_number(a))
    elif a.kind == "logical":
        result = V.Logical(not V.is_true(a))
    elif a.kind in ("block", "inline", "string"):
        result = a
    else:
        fail(f"cannot negate {a.kind}", "Type Error")
    if setter:
        setter(result)
    return result


def _color_addsub(a, b, subtract: bool) -> V.Value:
    ia, ib = V.color_to_int(a.data), V.color_to_int(b.data)
    ra, ga, ba, aa = (ia >> 24) & 0xFF, (ia >> 16) & 0xFF, (ia >> 8) & 0xFF, ia & 0xFF
    rb, gb, bb, ab = (ib >> 24) & 0xFF, (ib >> 16) & 0xFF, (ib >> 8) & 0xFF, ib & 0xFF
    if subtract:
        ch = lambda x, y: max(0, x - y)
    else:
        ch = lambda x, y: min(255, x + y)
    out = ((ch(ra, rb) << 24) | (ch(ga, gb) << 16) | (ch(ba, bb) << 8) | ch(aa, ab))
    return V.Color(V.int_to_color(out).lstrip("#"))


def _num_pair(a, b, op):
    """Mixed number arithmetic mirroring upstream's operator lattice:
    Complex -> Complex; any Rational (plus Integer/Floating) -> Rational;
    otherwise ``num_result``.  Floating<->Rational mixing keeps a Rational
    result, like upstream (``toRational`` coercion), not a Floating."""
    ka, kb = a.kind, b.kind
    fa, fb = to_number(a), to_number(b)
    if "complex" in (ka, kb):
        # upstream's operator lattice never has a Rational||Complex case,
        # in either order (complex is only ever mixed with int/float/complex)
        if ka == "complex":
            if kb not in ("integer", "floating", "rational", "complex"):
                fail(f"cannot combine {a.kind} and {b.kind}", "Type Error")
        elif kb == "complex" and ka in ("rational",):
            # upstream's lattice has no Rational||Complex case
            fail(f"cannot combine {a.kind} and {b.kind}", "Type Error")
        if op == "+":
            return V.Complex(fa + fb)
        if op == "-":
            return V.Complex(fa - fb)
        if op == "*":
            return V.Complex(fa * fb)
        return V.Complex(fa / fb)
    if "rational" in (ka, kb):
        def frac(v, k):
            if k == "rational":
                return v.data
            if k == "integer":
                return Fraction(v.data, 1)
            from ..nimrational import nim_to_rational_float
            return nim_to_rational_float(v.data)  # like upstream toRational(float)
        ra, rb = frac(a, ka), frac(b, kb)
        if op == "+":
            return V.Rational(ra + rb)
        if op == "-":
            return V.Rational(ra - rb)
        if op == "*":
            return V.Rational(ra * rb)
        return V.Rational(ra / rb)
    if op == "+":
        return num_result(fa + fb)
    if op == "-":
        return num_result(fa - fb)
    if op == "*":
        return num_result(fa * fb)
    return num_result(fa / fb)


def _add_values(a: V.Value, b: V.Value) -> V.Value:
    if is_num(a) and is_num(b):
        return _num_pair(a, b, "+")
    if a.kind == "char" and b.kind == "char":
        return V.String(a.data + b.data)
    if a.kind in ("block", "inline") and b.kind in ("block", "inline"):
        return V.Block(a.data + b.data)
    if a.kind == "string" and b.kind in ("string", "char"):
        return V.String(a.data + (b.data if b.kind == "string" else b.data))
    if a.kind == "dictionary" and b.kind == "dictionary":
        d = V.Dictionary(dict(a.data))
        d.data.update(b.data)
        return d
    if a.kind == "quantity" and b.kind == "quantity":
        from ..quantities import quantity_add
        return quantity_add(a, b)
    if a.kind == "quantity" and is_plain_num(b):  # quantity left; no :complex
        return V.Quantity(_add_values(a.value, b), a.unit, atoms=a.atoms)
    if a.kind == "logical" and b.kind == "logical":
        return V.Logical(V.is_true(a) or V.is_true(b))
    if a.kind == "color" and b.kind == "color":
        return _color_addsub(a, b, subtract=False)
    fail(f"cannot add {a.kind} and {b.kind}", "Type Error")


def _sub_values(a: V.Value, b: V.Value) -> V.Value:
    if is_num(a) and is_num(b):
        return _num_pair(a, b, "-")
    if a.kind == "quantity" and b.kind == "quantity":
        from ..quantities import quantity_sub
        return quantity_sub(a, b)
    if a.kind == "quantity" and is_plain_num(b):  # quantity left; no :complex
        return V.Quantity(_num_pair(a.value, b, "-"), a.unit, atoms=a.atoms)
    fail(f"cannot subtract {b.kind} from {a.kind}", "Type Error")


def _int_div(x: int, y: int) -> int:
    if y == 0:
        raise ArturoError("Arithmetic Error", "Division by zero")
    q = abs(x) // abs(y)
    return q if (x >= 0) == (y >= 0) else -q


def _div_values(a, b):
    if a.kind == "integer" and b.kind == "integer":
        return V.Integer(_int_div(a.data, b.data))
    if is_num(a) and is_num(b):
        x, y = to_number(a), to_number(b)
        if y == 0:
            raise ArturoError("Arithmetic Error", "Division by zero")
        if "complex" in (a.kind, b.kind):
            if a.kind != "complex" and b.kind == "complex" and a.kind == "rational":
                fail(f"cannot divide {a.kind} by {b.kind}", "Type Error")
            return V.Complex(complex(x) / complex(y))
        if "rational" in (a.kind, b.kind):
            return _num_pair(a, b, "/")
        return V.Floating(float(x) / float(y))
    if a.kind == "quantity" and b.kind == "quantity":
        from ..quantities import quantity_div
        return quantity_div(a, b)
    if a.kind == "quantity" and is_plain_num(b):
        return V.Quantity(_num_pair(a.value, b, "/"), a.unit, atoms=a.atoms)
    fail(f"cannot divide {a.kind} by {b.kind}", "Type Error")


def _mod_values(a, b):
    if a.kind == "complex" or b.kind == "complex":
        fail(f"cannot use mod on {a.kind} and {b.kind}", "Type Error")
    if a.kind == "integer" and b.kind == "integer":
        y = b.data
        if y == 0:
            raise ArturoError("Arithmetic Error", "Division by zero")
        x = a.data
        r = abs(x) % abs(y)
        return V.Integer(r if x >= 0 else -r)
    if not (is_num(a) and is_num(b)):
        fail(f"cannot use mod on {a.kind} and {b.kind}", "Type Error")
    x, y = to_number(a), to_number(b)
    if y == 0:
        raise ArturoError("Arithmetic Error", "Division by zero")

    def frac(v, k):
        if k == "rational":
            return v.data
        if k == "integer":
            return Fraction(v.data, 1)
        from ..nimrational import nim_to_rational_float
        return nim_to_rational_float(v.data)

    if "rational" in (a.kind, b.kind):
        # exact rational mod: truncating quotient, exact remainder
        fx, fy = frac(a, a.kind), frac(b, b.kind)
        q = fx / fy
        tq = abs(q.numerator) // abs(q.denominator)
        if q < 0:
            tq = -tq
        return V.Rational(fx - tq * fy)
    return V.Floating(math.fmod(float(x), float(y)))
