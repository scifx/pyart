"""
numbers.py - math, trigonometry, statistics and number predicates.
"""
from __future__ import annotations

import cmath
import math
import random as _random
from fractions import Fraction
from typing import List

from .. import values as V
from ..py import pyword, pymeta
from ..evaluator import ArturoError, MISSING
from . import *
from . import (attr, attr_true, fail, impl, is_num, num_result, seq_of,
               to_float, to_int, to_number, range_values)
from . import _aggregate, _concat, _int_items


def _num(v: V.Value):
    return to_number(v)


def _wrap(x):
    if isinstance(x, float):
        return V.Floating(x)
    return V.Integer(int(x))


def _float_fn(name, fn):
    def impl_fn(ev, args):
        value = args[0]
        if value.kind == "quantity":
            return V.Quantity(_wrap(fn(_num(value.value))), value.unit)
        if value.kind == "complex":
            fail(f"cannot apply {name} to complex", "Type Error")
        return _wrap(fn(_num(value)))

    impl(name)(pymeta(name=name,
                      args={"x": ":number"},
                      returns=":floating",
                      doc=f"{name} of the given number")(impl_fn))


def _recip(x):
    """1/x that returns signed infinity instead of raising."""
    if x == 0.0:
        return math.copysign(math.inf, x) if math.copysign(1.0, x) >= 0 else -math.inf
    try:
        return 1.0 / x
    except ZeroDivisionError:
        return math.copysign(math.inf, x)


def _nan_on_domain(fn):
    def wrapper(x):
        try:
            return fn(x)
        except ValueError:
            return float("nan")
    return wrapper


def _atanh_fn(x):
    ax = abs(x)
    if ax == 1.0:
        return math.copysign(math.inf, x)
    if ax > 1.0 or x != x:
        return float("nan")
    return math.atanh(x)


def _inv(fn):
    """fn(1/x) with signed-infinity reciprocal."""
    return lambda x: fn(_recip(x))


_TRIG_FLOAT = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "cot": lambda x: _recip(math.tan(x)) if math.tan(x) != 0.0 else _recip(math.tan(x)),
    "sec": lambda x: _recip(math.cos(x)),
    "csec": lambda x: _recip(math.sin(x)),
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "coth": lambda x: _recip(math.tanh(x)),
    "sech": lambda x: _recip(math.cosh(x)),
    "csch": lambda x: _recip(math.sinh(x)),
    "asin": _nan_on_domain(math.asin),
    "acos": _nan_on_domain(math.acos),
    "atan": math.atan,
    "acot": lambda x: math.atan(_recip(x)),
    "asec": _nan_on_domain(lambda x: math.acos(_recip(x))),
    "acsc": _nan_on_domain(lambda x: math.asin(_recip(x))),
    "asinh": math.asinh,
    "acosh": _nan_on_domain(lambda x: math.acosh(x) if x >= 1.0 or x != x else float("nan")),
    "atanh": _atanh_fn,
    "acoth": lambda x: _atanh_fn(_recip(x)),
    "asech": _nan_on_domain(lambda x: math.acosh(_recip(x)) if _recip(x) >= 1.0 else float("nan")),
    "acsch": lambda x: math.asinh(_recip(x)),
    # upstream alias names (actan = arccot, asec = arcsec, ...)
    "actan": lambda x: math.atan(_recip(x)),
    "actanh": lambda x: _atanh_fn(_recip(x)),
    "acsec": _nan_on_domain(lambda x: math.asin(_recip(x))),
    "acsech": lambda x: math.asinh(_recip(x)),
    "ctan": lambda x: _recip(math.tan(x)),
    "ctanh": lambda x: _recip(math.tanh(x)),
    "csech": lambda x: _recip(math.sinh(x)),
}


def _csqrt(z):
    return cmath.sqrt(z)


def _clog(z):
    return cmath.log(z)


_TRIG_COMPLEX = {
    "sin": cmath.sin,
    "cos": cmath.cos,
    "tan": cmath.tan,
    "cot": lambda z: cmath.cos(z) / cmath.sin(z),
    "sec": lambda z: 1.0 / cmath.cos(z),
    "csec": lambda z: 1.0 / cmath.sin(z),
    "sinh": cmath.sinh,
    "cosh": cmath.cosh,
    "tanh": cmath.tanh,
    "coth": lambda z: cmath.cosh(z) / cmath.sinh(z),
    "sech": lambda z: 2.0 / (cmath.exp(z) + cmath.exp(-z)),
    "csch": lambda z: 2.0 / (cmath.exp(z) - cmath.exp(-z)),
    "asin": lambda z: -1j * cmath.log(1j * z + _csqrt(1.0 - z * z)),
    "acos": lambda z: -1j * cmath.log(z + _csqrt(z * z - 1.0)),
    "atan": lambda z: 0.5j * (cmath.log(1.0 - 1j * z) - cmath.log(1.0 + 1j * z)),
    "acot": lambda z: 0.5j * (cmath.log(1.0 - 1j / z) - cmath.log(1.0 + 1j / z)),
    "asec": lambda z: -1j * cmath.log(1j * _csqrt(1.0 - 1.0 / (z * z)) + 1.0 / z),
    "acsc": lambda z: -1j * cmath.log(_csqrt(1.0 - 1.0 / (z * z)) + 1j / z),
    "asinh": lambda z: cmath.log(z + _csqrt(z * z + 1.0)),
    "acosh": lambda z: cmath.log(z + _csqrt(z * z - 1.0)),
    "atanh": lambda z: 0.5 * cmath.log((1.0 + z) / (1.0 - z)),
    "acoth": lambda z: 0.5 * (cmath.log(1.0 + 1.0 / z) - cmath.log(1.0 - 1.0 / z)),
    "asech": lambda z: cmath.log(1.0 / z + _csqrt(1.0 / z + 1.0) * _csqrt(1.0 / z - 1.0)),
    "acsch": lambda z: cmath.log(1.0 / z + _csqrt(1.0 / (z * z) + 1.0)),
    "actan": lambda z: 0.5j * (cmath.log(1.0 - 1j / z) - cmath.log(1.0 + 1j / z)),
    "actanh": lambda z: 0.5 * (cmath.log(1.0 + 1.0 / z) - cmath.log(1.0 - 1.0 / z)),
    "acsec": lambda z: -1j * cmath.log(_csqrt(1.0 - 1.0 / (z * z)) + 1j / z),
    "acsech": lambda z: cmath.log(1.0 / z + _csqrt(1.0 / (z * z) + 1.0)),
    "ctan": lambda z: cmath.cos(z) / cmath.sin(z),
    "ctanh": lambda z: cmath.cosh(z) / cmath.sinh(z),
    "csech": lambda z: 2.0 / (cmath.exp(z) - cmath.exp(-z)),
}


def _quantity_in_rad(value):
    from .. import units as _U
    from ..quantities import convert_to, frac_of_value
    atoms = _U.table().try_parse("rad")
    if atoms is None:
        fail("cannot convert quantity to radians", "Conversion Error")
    converted = convert_to(value, atoms)
    return float(frac_of_value(converted.value))


def _trig_fn(name):
    ff = _TRIG_FLOAT[name]
    cf = _TRIG_COMPLEX[name]

    def impl_fn(ev, args):
        value = args[0]
        if value.kind == "quantity":
            return V.Floating(ff(_quantity_in_rad(value)))
        if value.kind == "complex":
            return V.Complex(cf(value.data))
        if value.kind == "rational":
            from ..nimrational import nim_to_rational
            result = ff(float(value.data))
            return V.Rational(nim_to_rational(result))
        return V.Floating(ff(_num(value)))

    impl(name)(pymeta(name=name,
                      args={"x": ":number"},
                      returns=":floating",
                      doc=f"{name} of the given number")(impl_fn))


for _name in [
    "sin", "cos", "tan", "cot", "sec", "csec",
    "sinh", "cosh", "tanh", "coth", "sech", "csch",
    "asin", "acos", "atan", "acot", "asec", "acsc",
    "asinh", "acosh", "atanh", "acoth", "asech", "acsch",
    "actan", "actanh", "acsec", "acsech",
    "ctan", "ctanh", "csech",
]:
    _trig_fn(_name)


for _name, _fn in [
    ("cbrt", lambda x: math.copysign(abs(x) ** (1 / 3), x)),
    ("gamma", math.gamma), ("log10", math.log10), ("exp10", lambda x: 10 ** x),
]:
    _float_fn(_name, _fn)


@impl("exp")
def _exp(ev, args):
    value = args[0]
    if value.kind == "complex":
        return V.Complex(cmath.exp(value.data))
    if value.kind == "quantity":
        return V.Quantity(_wrap(math.exp(_num(value.value))), value.unit)
    return _wrap(math.exp(_num(value)))


@impl("sqrt")
def _sqrt(ev, args):
    value = args[0]
    if value.kind == "quantity":
        return V.Quantity(_wrap(math.sqrt(_num(value.value))), value.unit)
    if value.kind == "complex":
        return V.Complex(_csqrt(value.data))
    x = _num(value)
    if x < 0.0:
        return V.Floating(float("nan"))
    result = math.sqrt(x)
    return V.Floating(result)


@impl("ln")
def _ln(ev, args):
    value = args[0]
    if value.kind == "complex":
        return V.Complex(_clog(value.data))
    if value.kind == "quantity":
        x = _num(value.value)
        if x == 0.0:
            return V.Floating(float("-inf"))
        if x < 0.0:
            return V.Floating(float("nan"))
        return V.Quantity(_wrap(math.log(x)), value.unit)
    x = _num(value)
    if x == 0.0:
        return V.Floating(float("-inf"))
    if x < 0.0:
        return V.Floating(float("nan"))
    return V.Floating(math.log(x))


@impl("log")
def _log(ev, args):
    x_val, base_val = args[0], args[1]
    if x_val.kind == "complex" or base_val.kind == "complex":
        x = x_val.data if x_val.kind == "complex" else complex(_num(x_val), 0.0)
        base = base_val.data if base_val.kind == "complex" else complex(_num(base_val), 0.0)
        return V.Complex(cmath.log(x, base))
    try:
        if _num(x_val) == 0:  # log(0) is -inf, like the reference binary
            return V.Floating(float("-inf"))
        return V.Floating(math.log(_num(x_val), _num(base_val)))
    except ValueError:
        return V.Floating(float("nan"))


@impl("atan2")
def _atan2(ev, args):
    return V.Floating(math.atan2(_num(args[0]), _num(args[1])))


@impl("hypot")
def _hypot(ev, args):
    return V.Floating(math.hypot(_num(args[0]), _num(args[1])))


@impl("floor")
def _floor(ev, args):
    value = args[0]
    return V.Integer(math.floor(_num(value)))


@impl("ceil")
def _ceil(ev, args):
    value = args[0]
    return V.Integer(math.ceil(_num(value)))


@impl("round")
def _round(ev, args):
    from decimal import Decimal, ROUND_HALF_UP

    value = args[0]
    to = attr(ev, "to", None)

    def _half_away_int(fr):
        """Round an exact Fraction to an integer, halves away from zero."""
        if fr >= 0:
            return math.floor(fr + Fraction(1, 2))
        return -math.floor(-fr + Fraction(1, 2))

    def _fraction_of(v):
        if v.kind == "rational":
            return v.data if isinstance(v.data, Fraction) else Fraction(v.data)
        return Fraction(_num(v)).limit_denominator(10**18) if v.kind == "floating" \
            else Fraction(to_int(v))

    if to is not None:
        digits = to_int(to)
        if value.kind == "rational":
            fr = _fraction_of(value)
            scaled = abs(fr) * (10 ** abs(digits)) if digits >= 0 else abs(fr) / (10 ** (-digits))
            q = _half_away_int(scaled)
            result = Fraction(q if fr >= 0 else -q, 10 ** digits) if digits >= 0 \
                else Fraction((q if fr >= 0 else -q) * (10 ** (-digits)), 1)
            return V.Floating(float(result))
        # decimal-aware half-away-from-zero (the VM does the same: 2.675 -> 2.68)
        d = Decimal(repr(_num(value)))
        quantum = Decimal(1).scaleb(-digits)
        return V.Floating(float(d.quantize(quantum, rounding=ROUND_HALF_UP)))

    if value.kind == "rational":
        return V.Floating(float(_half_away_int(_fraction_of(value))))
    x = _num(value)
    if x >= 0:
        return V.Floating(float(math.floor(x + 0.5)))
    return V.Floating(float(-math.floor(-x + 0.5)))


@impl("powmod")
def _powmod(ev, args):
    a, b, m = to_int(args[0]), to_int(args[1]), to_int(args[2])
    return V.Integer(pow(a, b, m))


@impl("gcd")
def _gcd(ev, args):
    values = args[0].data if isinstance(args[0], V.Block) else [args[0]]
    result = 0
    for v in values:
        result = math.gcd(result, to_int(v))
    return V.Integer(result)


@impl("lcm")
def _lcm(ev, args):
    values = args[0].data if isinstance(args[0], V.Block) else [args[0]]
    result = 1
    for v in values:
        result = abs(result * to_int(v)) // math.gcd(result, to_int(v)) if result else 0
    return V.Integer(result)


@impl("factorial")
def _factorial(ev, args):
    n = to_int(args[0])
    if n < 0:
        fail("factorial", "Invalid Operation")
    return V.Integer(math.factorial(n))


_PRIME_LIST_FACTOR_LIMIT = 10 ** 12


_primes = []            # cached primes, ascending
_primes_limit = 1       # ... up to and including this value


def _prime_list(limit: int):
    """Every prime ``<= limit`` (cached, backed by the shared sieve)."""
    global _primes_limit
    if limit > _primes_limit:
        if limit > _SIEVE_CAP:
            return _local_primes(limit)
        if _sieve_limit <= limit:
            _sieve_grow(max(limit + 1, _SIEVE_MIN))
        flags = _sieve_flags
        _primes.extend(i for i in range(_primes_limit + 1, limit + 1) if flags[i])
        _primes_limit = limit
    return _primes


def _local_primes(limit: int):
    flags = bytearray(b"\x01") * (limit + 1)
    flags[0:2] = b"\x00\x00"
    for i in range(2, math.isqrt(limit) + 1):
        if flags[i]:
            flags[i * i::i] = b"\x00" * len(flags[i * i::i])
    return [i for i in range(2, limit + 1) if flags[i]]


def _factorize(n: int):
    """Prime factorisation of ``n`` as ``[(prime, exponent), ...]``."""
    factors = []
    remaining = n
    for p in _prime_list(math.isqrt(n)):
        if p * p > remaining:
            break
        if remaining % p == 0:
            exponent = 0
            while remaining % p == 0:
                remaining //= p
                exponent += 1
            factors.append((p, exponent))
    if remaining > 1:
        factors.append((remaining, 1))
    return factors


def _all_divisors(n: int, prime_only: bool = False):
    """Divisors of ``n`` in ascending order (or its prime factors)."""
    if n < 1:
        return []
    if n > _PRIME_LIST_FACTOR_LIMIT:
        # trial division by every integer is the only option for huge inputs
        if prime_only:
            out = []
            d = 2
            while d * d <= n:
                while n % d == 0:
                    out.append(d)
                    n //= d
                d += 1 if d == 2 else 2
            if n > 1:
                out.append(n)
            return out
        out = []
        i = 1
        while i * i <= n:
            if n % i == 0:
                out.append(i)
                if i != n // i:
                    out.append(n // i)
            i += 1
        return sorted(out)
    factors = _factorize(n)
    if prime_only:
        out = []
        for prime, exponent in factors:
            out.extend([prime] * exponent)
        return out
    divisors = [1]
    for prime, exponent in factors:
        power = 1
        extension = []
        for _ in range(exponent):
            power *= prime
            extension.extend([d * power for d in divisors])
        divisors.extend(extension)
    divisors.sort()
    return divisors


@builtin("factors", arity=1, attrs=["prime"])
def _factors(ev, args):
    """``factors`` - all divisors; ``factors.prime`` - prime factorisation."""
    values = _all_divisors(abs(to_int(args[0])), attr_true(ev, "prime"))
    return V.Block([V.Integer(v) for v in values])


@pyword(name="divisors")
def divisors(x: int) -> list:
    """list the divisors of an integer in ascending order"""
    return _all_divisors(abs(x))


_MR_BASES_SMALL = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)


# ---------------------------------------------------------------------------
# Dense primality
# ---------------------------------------------------------------------------
# Programs that filter ranges with ``prime?`` ask the same question millions of
# times, always for (nearly) the same bounded domain.  Trial division is then
# the bottleneck, so once the queries look dense we answer them from a lazily
# grown segmented sieve instead.  Big/sparse queries keep using trial division
# and Miller-Rabin, so error semantics are untouched.
_SIEVE_CAP = 32_000_000     # largest number we are willing to keep flags for
_SIEVE_MIN = 1 << 16        # first block size
_SIEVE_EAGER = 1 << 20      # always sieve up to here (1 MiB of flags)
_SIEVE_DENSE_AFTER = 512    # ... and beyond it after this many queries

_sieve_flags = None         # bytearray: flags[n] is 1 when n is prime
_sieve_limit = 0            # exclusive upper bound of the sieved window
_sieve_calls = 0


def _sieve_grow(target: int) -> None:
    """Extend the sieve window to cover ``[0, target)``."""
    global _sieve_flags, _sieve_limit
    target = min(target, _SIEVE_CAP)
    limit = _sieve_limit
    flags = _sieve_flags
    if flags is None or limit == 0:
        flags = bytearray(b"\x01" * max(target, 2))
        flags[0] = 0
        if target > 1:
            flags[1] = 0
        root = math.isqrt(max(target, 2) - 1)
        for i in range(2, root + 1):
            if flags[i]:
                start = i * i
                flags[start:target:i] = b"\x00" * (((target - 1 - start) // i) + 1)
        _sieve_flags = flags
        _sieve_limit = target
        return
    if target <= limit:
        return
    flags.extend(b"\x01" * (target - limit))
    root = math.isqrt(target - 1)
    # every prime up to ``root`` is already flagged in the old window
    for p in range(2, root + 1):
        if flags[p]:
            start = max(p * p, ((limit + p - 1) // p) * p)
            if start < target:
                flags[start:target:p] = b"\x00" * (((target - 1 - start) // p) + 1)
    _sieve_limit = target


def _sieve_prime(n: int) -> bool:
    """``n`` within the sieved window, growing it when needed."""
    if n >= _sieve_limit:
        _sieve_grow(min(_SIEVE_CAP, max(n + 1, _SIEVE_MIN, _sieve_limit * 2)))
    if n >= _sieve_limit:  # pragma: no cover - capped
        return _trial_division_prime(n)
    return bool(_sieve_flags[n])


def _trial_division_prime(n: int) -> bool:
    if n < 2:
        return False
    for p in _MR_BASES_SMALL:
        if n % p == 0:
            return n == p
    if n < 1000000 * 1000000:
        i = 41
        while i * i <= n:
            if n % i == 0 or n % (i + 2) == 0:
                return False
            i += 6
        return True
    # write n-1 as d * 2**s
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    bases = list(_MR_BASES_SMALL)
    if n >= 3317044064679887385961981:  # deterministic bases are not enough
        import random
        rnd = random.Random(0xA47)
        bases += [rnd.randrange(41, n - 2) for _ in range(20)]
    for a in bases:
        a %= n
        if a < 2:
            continue
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _is_prime(n: int) -> bool:
    """Primality of ``n`` - dense small queries are answered by a sieve.

    The reference implementation switches to GMP's ``probablyPrime`` for big
    integers, so a probabilistic test above the sieve window is exactly what
    Arturo does.
    """
    global _sieve_calls
    if n < 2:
        return False
    if n < _SIEVE_CAP:
        if n < _sieve_limit:
            return bool(_sieve_flags[n])
        if n <= _SIEVE_EAGER or _sieve_calls >= _SIEVE_DENSE_AFTER:
            return _sieve_prime(n)
    _sieve_calls += 1
    return _trial_division_prime(n)


@impl("prime?")
def _prime_q(ev, args):
    return V.Logical(_is_prime(to_int(args[0])))


@impl("angle")
def _angle(ev, args):
    value = args[0]
    if value.kind != "complex":
        fail(f"cannot get phase of {value.kind}", "Type Error")
    z = value.data
    return V.Floating(math.atan2(z.imag, z.real))


@impl("clamp")
def _clamp(ev, args):
    value, bounds = args[0], args[1]
    _NUMERIC_KINDS = ("integer", "floating", "rational")
    if value.kind not in _NUMERIC_KINDS:
        fail(f"cannot clamp using {value.kind}", "Type Error")
    if bounds.kind == "range":
        if not getattr(bounds, "numeric", True):
            fail("cannot clamp using non-numeric range", "Type Error")
        start, stop, step = bounds.data
        # mirror upstream min()/max() over the arithmetic progression:
        # an infinite forward range is unbounded above, an infinite
        # backward one unbounded below; items are start, start +/- step, ...
        step = abs(step or 1)
        inf = float("inf")

        def _is_inf(x):
            return isinstance(x, float) and math.isinf(x)

        def _last_forward(s, e):
            return s + step * (abs(e - s) // step)

        if start <= stop:  # forward
            lo = start
            hi = inf if _is_inf(stop) else _last_forward(start, stop)
        else:  # backward
            hi = start
            if _is_inf(start):
                lo = -inf
            else:
                lo = start - step * (abs(stop - start) // step)
    elif bounds.kind in ("block", "inline"):
        if len(bounds.data) != 2:
            fail("block bounds must contain exactly 2 elements", "Type Error")
        first, second = bounds.data[0], bounds.data[1]
        for elem in (first, second):
            if elem.kind not in _NUMERIC_KINDS:
                fail(f"cannot clamp using {elem.kind}", "Type Error")
        try:
            _lo_v, _hi_v = to_number(first), to_number(second)
            lo, hi = (first, second) if _lo_v <= _hi_v else (second, first)
        except ArturoError:
            lo, hi = first, second
    else:
        fail(f"cannot clamp using {bounds.kind}", "Type Error")
    def _wrap(x):
        if isinstance(x, V.Value):
            return x
        return V.Integer(x) if isinstance(x, int) else V.Floating(float(x))

    lo, hi = _wrap(lo), _wrap(hi)
    lo_v, hi_v = to_number(lo), to_number(hi)
    val = to_number(value)
    if val < lo_v:
        return lo
    if val > hi_v:
        return hi
    return value


@impl("conj")
def _conj(ev, args):
    value = args[0]
    if value.kind != "complex":
        fail(f"cannot get conjugate of {value.kind}", "Type Error")
    return V.Complex(complex(value.data.real, -value.data.imag))


@impl("digits")
def _digits(ev, args):
    value = args[0]
    base = attr(ev, "base", None)
    if base is not None and value.kind == "integer":
        b = to_int(base)
        n = abs(value.data)
        if b > 1:
            out = []
            append = out.append
            while True:
                n, digit = divmod(n, b)
                append(digit)
                if n == 0:
                    break
            out.reverse()
            return V.Block([V.Integer(d) for d in out])
        out = []
        while True:
            out.append(V.Integer(n % b))
            n //= b
            if n == 0:
                break
        return V.Block(list(reversed(out)))
    if value.kind == "integer":
        return V.Block([V.Integer(int(c)) for c in str(abs(value.data))])
    if value.kind == "string":
        return V.Block([V.Integer(int(c)) for c in value.data if c.isdigit()])
    return V.Block([V.Integer(int(c)) for c in str(value.data) if c.isdigit()])


@impl("numerator")
def _numerator(ev, args):
    value = args[0]
    if value.kind == "rational":
        return V.Integer(value.data.numerator)
    return V.Integer(to_int(value))


@impl("denominator")
def _denominator(ev, args):
    value = args[0]
    if value.kind == "rational":
        return V.Integer(value.data.denominator)
    return V.Integer(1)


@impl("reciprocal")
def _reciprocal(ev, args):
    value = args[0]
    if value.kind == "integer":
        return V.Rational(1, value.data)
    if value.kind == "rational":
        fr = value.data
        return V.Rational(fr.denominator, fr.numerator)
    return V.Floating(1.0 / to_float(value))


@impl("random")
def _random_fn(ev, args):
    a, b = args[0], args[1]
    if a.kind in ("block", "inline"):
        return _random.choice(a.data)
    if a.kind == "string":
        return V.Char(_random.choice(a.data))
    lo, hi = to_int(a), to_int(b)
    if lo > hi:
        lo, hi = hi, lo
    return V.Integer(_random.randint(lo, hi))


# -- predicates --------------------------------------------------------------
def _pred(name, fn):
    def pred(ev, args):
        value = args[0]
        if value.kind in ("quantity",):
            value = value.value
        if not is_num(value):
            return V.Logical(False)
        return V.Logical(fn(to_number(value)))

    impl(name)(pred)


_pred("even?", lambda x: x % 2 == 0)
_pred("odd?", lambda x: x % 2 != 0)


_pred("positive?", lambda x: x > 0)
_pred("negative?", lambda x: x < 0)


@impl("even?")
def _even(ev, args):
    value = args[0]
    return V.Logical(is_num(value) and to_number(value) % 2 == 0)


@impl("odd?")
def _odd(ev, args):
    value = args[0]
    return V.Logical(is_num(value) and to_number(value) % 2 != 0)


@impl("infinite?")
def _infinite(ev, args):
    value = args[0]
    if is_num(value):
        x = to_number(value)
        return V.Logical(x == float("inf") or x == float("-inf"))
    return V.Logical(False)


# -- statistics --------------------------------------------------------------


# -- constants ---------------------------------------------------------------
def register_constants(library) -> None:
    from ..builtins import quantities as _quantities

    library.constants = {
        **_quantities.CONSTANTS,
        # Arturo's numeric constants (``epsilon`` is Euler's number!)
        "pi": V.Floating(math.pi),
        "tau": V.Floating(math.tau),
        "epsilon": V.Floating(math.e),
        "infinite": V.Floating(float("inf")),
        "∞": V.Floating(float("inf")),
        # logic constants
        "true": V.TRUE,
        "false": V.FALSE,
        "maybe": V.Logical("maybe"),
        # nil-ish constants
        "null": V.NULL,
        "ø": V.NULL,
        "∅": V.NULL,
        "any": V.ANY,
        "_": V.ANY,
        # error kinds (used with ``try`` / ``panic``)
        **{
            name: V.String(name[:1].upper() + name[1:])
            for name in (
                "arithmeticError", "assertionError", "conversionError", "indexError",
                "libraryError", "nameError", "packageError", "runtimeError",
                "syntaxError", "systemError", "typeError", "uiError", "valueError",
                "vmError",
            )
        },
    }

@impl("abs")
def _abs(ev, args):
    a = args[0]
    if is_num(a):
        return num_result(abs(to_number(a)))
    if a.kind == "quantity":
        from ..quantities import quantity_abs
        return quantity_abs(a)
    fail(f"cannot get absolute value of {a.kind}", "Type Error")

@impl("sign")
def _sign(ev, args):
    a = args[0]
    if a.kind == "complex":
        z = a.data
        if z.real > 0.0 or (z.real == 0.0 and z.imag > 0.0):
            return V.Integer(1)
        if z.real < 0.0 or (z.real == 0.0 and z.imag < 0.0):
            return V.Integer(-1)
        return V.Integer(0)
    if a.kind == "quantity":
        from ..quantities import frac_of_value
        frac = frac_of_value(a.value)
        return V.Integer(1 if frac > 0 else (-1 if frac < 0 else 0))
    x = to_number(a)
    return num_result(1 if x > 0 else (-1 if x < 0 else 0))

@impl("sum")
def _sum(ev, args):
    value = args[0]
    kind = value.kind
    if kind == "range":
        start, stop, step = value.data
        if not isinstance(start, float) and not isinstance(stop, float):
            return V.Integer(sum(range_values(value)))
    elif kind in ("block", "inline"):
        ints = _int_items(value.data)
        if ints:
            return V.Integer(sum(ints))
    elif kind == "dictionary":
        ints = _int_items(list(value.data.values()))
        if ints:
            return V.Integer(sum(ints))

    def total(items):
        acc = items[0]
        for item in items[1:]:
            if is_num(acc) and is_num(item):
                acc = num_result(to_number(acc) + to_number(item))
            else:
                acc = _concat(acc, item)
        return acc

    return _aggregate(ev, args, total)

@impl("product")
def _product(ev, args):
    value = args[0]
    if value.kind in ("block", "inline"):
        ints = _int_items(value.data)
        if ints:
            result = 1
            for item in ints:
                result *= item
            return V.Integer(result)
    elif value.kind == "range":
        start, stop, step = value.data
        if not isinstance(start, float) and not isinstance(stop, float):
            result = 1
            for item in range_values(value):
                result *= item
            return V.Integer(result)

    def prod(items):
        acc = items[0]
        for item in items[1:]:
            acc = num_result(to_number(acc) * to_number(item))
        return acc

    return _aggregate(ev, args, prod, identity=V.Integer(1))
