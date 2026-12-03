"""Arithmetic between `:date` values and time `:quantity` values.

Port of the fork's ``src/helpers/datearithmetic.nim`` (scifx/Arturo-Future).

Upstream ``arturo-lang/arturo`` has no `date + quantity` / `date - date`
support at all: `+` and `-` fall through to the generic *"cannot add date and
quantity"* type error, even though its own `add`/`sub` info examples show
exactly that (Files../Arithmetic.nim).  The fork implements it; this module
follows the fork's semantics:

* ``date - date``  -> the **real elapsed time** as a ``:quantity`` in seconds.
  Both dates are reduced to absolute instants first, so UTC offsets are
  respected: the same wall-clock time in two zones is *not* zero elapsed.
  The result stays rational (``n/1000000000``) so nanosecond precision
  survives.
* ``date + quantity`` / ``date - quantity`` -> a new ``:date`` shifted by the
  duration.

Calendar-aware vs. absolute units: ``mo`` and ``yr`` are *average* durations
(1 mo = 2629746 s, 1 yr = 31556952 s).  Adding them as fixed durations would
land at an odd time of day, so a quantity expressed **purely** in whole
months or years shifts the calendar instead (same rule as
``after.months:``/``after.years:``).  Everything else is an exact duration,
split into whole seconds + nanoseconds with integer arithmetic only - a
float64 has a 53-bit mantissa and would silently round past ~104 days.
"""
from __future__ import annotations

from fractions import Fraction
from typing import Tuple

from . import values as V
from . import quantities as Q
from . import units as U
from .evaluator import ArturoError

NANOSECONDS_PER_SECOND = 1_000_000_000

#: Python's `datetime` stores microseconds, so a shift is exact down to that
#: and every finer amount is lost.  Nim's `DateTime` (what the fork uses) is
#: nanosecond-capable, so `< 1 us` shifts differ from the fork by design -
#: `datearith_parity.py` asserts the microsecond limit instead of pretending.
RESOLUTION_NANOSECONDS = 1_000


def is_time_quantity(q: V.Value) -> bool:
    """Is this quantity a duration (i.e. of the ``time`` dimension)?"""
    table = U.table()
    return U.property_of_signature(table.signature_of(Q.q_atoms(q))) == "time"


def _seconds_atoms():
    return U.parse_unit("s")


def as_seconds(q: V.Value) -> Fraction:
    """Exact value of a time quantity, in seconds."""
    return Q.frac_of_value(Q.convert_to(q, _seconds_atoms()).value)


def _whole_calendar_unit(q: V.Value, unit: str):
    """(is_it, n) when `q` is expressed purely in whole `unit`."""
    if Q.q_atoms(q) != U.parse_unit(unit):
        return False, 0
    orig = Q.frac_of_value(q.value)
    if orig.denominator != 1:
        return False, 0
    return True, orig.numerator


def split_seconds_exactly(secs: Fraction) -> Tuple[int, int]:
    """Split exact seconds into (whole seconds, nanoseconds).

    Integer arithmetic only, so no float round-trip: truncates the
    sub-nanosecond remainder toward zero and keeps both components' signs
    consistent.
    """
    whole = int(secs)  # truncates toward zero, like Nim's `div`
    rem = secs - whole
    nanos = int(rem * NANOSECONDS_PER_SECOND)
    return whole, nanos


def date_difference(a, b) -> Fraction:
    """Real elapsed time between two datetimes, in seconds, exactly.

    Reducing to absolute instants means UTC offsets are respected.
    """
    delta = a - b
    whole = delta.days * 86400 + delta.seconds
    return Fraction(whole) + Fraction(delta.microseconds * 1000,
                                      NANOSECONDS_PER_SECOND)


def _shift_months(dt, months: int):
    """Calendar shift, clamping the day like ``initTimeInterval`` does."""
    month = dt.month - 1 + months
    year = dt.year + month // 12
    month = month % 12 + 1
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    days = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return dt.replace(year=year, month=month, day=min(dt.day, days[month - 1]))


def shift_date(dt, q: V.Value, negative: bool = False):
    """Shift `dt` by the time quantity `q` (fork: ``shiftDate``)."""
    import datetime as _dt

    is_months, n_months = _whole_calendar_unit(q, "mo")
    if is_months:
        return _shift_months(dt, -n_months if negative else n_months)

    is_years, n_years = _whole_calendar_unit(q, "yr")
    if is_years:
        return _shift_months(dt, (-n_years if negative else n_years) * 12)

    secs = as_seconds(q)
    if negative:
        secs = -secs
    whole, nanos = split_seconds_exactly(secs)
    # `datetime` keeps microseconds only (see RESOLUTION_NANOSECONDS)
    return dt + _dt.timedelta(seconds=whole, microseconds=nanos // 1000)


def _ensure_time_quantity(date_v: V.Value, quant_v: V.Value, operation: str):
    """A date may only be shifted by a duration, not by e.g. 3 meters."""
    if not is_time_quantity(quant_v):
        table = U.table()
        prop = U.property_of_signature(table.signature_of(Q.q_atoms(quant_v)))
        raise ArturoError(
            "Incompatible Quantity",
            f"Cannot {operation} date and quantity of property:\n"
            f"    {prop}")


def _fail_kind(a: V.Value, b: V.Value, verb: str) -> None:
    raise ArturoError("Type Error", f"cannot {verb} {a.kind} and {b.kind}")


# ---------------------------------------------------------------------------
# Operators (hook into arithmetic.py's `_add_values` / `_sub_values`)
# ---------------------------------------------------------------------------
def add_values(a: V.Value, b: V.Value) -> V.Value:
    """`date + quantity` / `quantity + date` -> :date."""
    if a.kind == "date" and b.kind == "quantity":
        _ensure_time_quantity(a, b, "add")
        return V.Date(shift_date(a.data, b))
    if a.kind == "quantity" and b.kind == "date":
        _ensure_time_quantity(b, a, "add")
        return V.Date(shift_date(b.data, a))
    _fail_kind(a, b, "add")


def sub_values(a: V.Value, b: V.Value) -> V.Value:
    """`date - quantity` -> :date; `date - date` -> :quantity in seconds."""
    if a.kind == "date" and b.kind == "quantity":
        _ensure_time_quantity(a, b, "subtract")
        return V.Date(shift_date(a.data, b, negative=True))
    if a.kind == "date" and b.kind == "date":
        diff = date_difference(a.data, b.data)
        return V.Quantity(Q.num_like_value(diff), "s")
    _fail_kind(a, b, "subtract")
