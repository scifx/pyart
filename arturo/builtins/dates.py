"""
dates.py - Arturo's date & time builtins (port of ``src/library/Dates.nim``).
"""
from __future__ import annotations

import datetime
import os

from .. import values as V
from ..py import pymeta, pyword
from ..nimtime import as_datetime
from . import attr, builtin, fail, impl, inplace, to_int


def _date_of(value) -> datetime.datetime:
    d = as_datetime(value)
    if d is None:
        fail("cannot use value as a date", "Type Error")
    return d


_PRETEND_ORIGIN = [None]   # monotonic origin of the pretended clock


def _clock() -> datetime.datetime:
    """The current instant, localised.

    The only place the date builtins read the wall clock; `now`, `past?`,
    `future?` and `today?` all go through it.  It honours
    ``ARTURO_PRETEND_NOW`` (an ISO-8601 instant, optionally with an offset),
    which `tools/example_assertions.py` sets so that clock-dependent examples
    can actually be *asserted* instead of skipped: upstream's examples pin a
    date in their `;` comments, so only a frozen clock can verify them.
    """
    pretend = os.environ.get("ARTURO_PRETEND_NOW")
    if pretend:
        # keep the documented offset: the examples print their local wall
        # clock *and* its zone (`2021-03-22T11:25:30+01:00`), so re-localising
        # would silently rewrite both sides of the comparison.
        #
        # The clock still *advances* with real time, from that origin.  It has
        # to: upstream's own examples call `now` several times
        # (`print now` / `after.weeks:2 now`) and print deltas of a few
        # seconds, which only a running clock can produce.
        import time as _time

        base = datetime.datetime.fromisoformat(pretend)
        if _PRETEND_ORIGIN[0] is None:
            _PRETEND_ORIGIN[0] = _time.monotonic()
        elapsed = _time.monotonic() - _PRETEND_ORIGIN[0]
        return base + datetime.timedelta(seconds=elapsed)
    return datetime.datetime.now().astimezone()


def _make_day_predicate(name: str, weekday: int):
    def predicate(ev, args):
        d = _date_of(args[0])
        return V.Logical(d.isoweekday() == weekday)

    predicate.__name__ = f"_{name}"
    return predicate


# Upstream's shipped examples are copy-pasted between the seven words (each
# shows `sunday?`); the honest port prints the word it documents instead.
_DAY_META = {
    "monday?": ("Monday",),
    "tuesday?": ("Tuesday",),
    "wednesday?": ("Wednesday",),
    "thursday?": ("Thursday",),
    "friday?": ("Friday",),
    "saturday?": ("Saturday",),
    "sunday?": ("Sunday",),
}

for _name, _weekday in (
    ("monday?", 1),
    ("tuesday?", 2),
    ("wednesday?", 3),
    ("thursday?", 4),
    ("friday?", 5),
    ("saturday?", 6),
    ("sunday?", 7),
):
    _day_name = _DAY_META[_name][0]
    impl(_name)(pymeta(
                  args={"date": [":date"]},
                  returns=":logical",
                  doc=f"check if given date is a {_day_name}",
                  example=[f"print {_name} now       ; checks if today is a {_day_name}"],
                  attrs={})(_make_day_predicate(_name, _weekday)))


@pymeta(args={"date": [":date"]}, returns=":logical",
        doc="check if given date is in the past",
        example=[
            "pastDate: before.weeks:2 now\nfutureDate: after.weeks:1 now\n\nprint past? futureDate      ; false\nprint past? pastDate        ; true\n\nprint past? now             ; true (\"now\" has already become past...)",
        ],
        attrs={})
@impl("past?")
def _past(ev, args):
    now = _clock()
    return V.Logical(now > _date_of(args[0]))


@pymeta(args={"date": [":date"]}, returns=":logical",
        doc="check if given date is in the future",
        example=[
            "futureDate: after.weeks:2 now\n\nprint future? now           ; false\nprint future? futureDate    ; true",
        ],
        attrs={})
@impl("future?")
def _future(ev, args):
    now = _clock()
    return V.Logical(now < _date_of(args[0]))


_SHIFT_ATTRS = ("nanoseconds", "milliseconds", "seconds", "minutes", "hours",
                "days", "weeks", "months", "years")

_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _shift(ev, when: datetime.datetime, sign: int) -> V.Date:
    """Apply every ``.nanoseconds/.milliseconds/.../years`` attribute.

    Upstream Dates.nim builds one ``initTimeInterval`` out of *all* the
    attributes and adds it in a single step - they compose rather than
    short-circuit, so ``after.months:1.days:3`` moves both.  The attributes
    are popped here whether or not they are set, because the table is global.
    """
    steps = {}
    for name in _SHIFT_ATTRS:
        value = attr(ev, name, None)
        if value is not None:
            steps[name] = sign * to_int(value)

    if not steps:
        # a bare `after`/`before` shifts by one day
        return V.Date(when + datetime.timedelta(days=sign))

    # calendar units first (upstream's TimeInterval applies years/months with
    # clamping, then the fixed-length units)
    years, months = steps.pop("years", 0), steps.pop("months", 0)
    if years or months:
        month = when.month - 1 + months
        year = when.year + years + month // 12
        month = month % 12 + 1
        days_in = _MONTH_DAYS[month - 1]
        if month == 2 and (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
            days_in = 29
        when = when.replace(year=year, month=month, day=min(when.day, days_in))

    micros = 0
    if "nanoseconds" in steps:
        micros += steps.pop("nanoseconds") // 1000
    if "milliseconds" in steps:
        micros += steps.pop("milliseconds") * 1000
    seconds = steps.pop("seconds", 0)
    when = when + datetime.timedelta(microseconds=micros, seconds=seconds,
                                     **{k: v for k, v in steps.items()})
    return V.Date(when)


def _shifted(ev, arg, sign: int):
    """``after``/``before``: shift in place for literals (Dates.nim)."""
    target, setter = inplace(ev, arg)
    shifted = _shift(ev, _date_of(target), sign)
    if setter is not None:
        setter(shifted)
        return V.VOID
    return shifted


# attribute audit (pyart, hand-verified 2026-11-30): hidden, not implemented: .nanoseconds .milliseconds
@pymeta(args={"date": [":literal", ":pathliteral", ":date"]}, returns=":date",
        doc="get date before given one using interval",
        example=[
            "print now\n; 2021-03-22T11:27:00+01:00\n\nprint before.weeks:2 now\n; 2021-03-08T11:27:14+01:00\n\nprint before.years:1 now\n; 2020-03-22T11:27:23+01:00",
        ],
        attrs={"nanoseconds": {"types": [":integer"], "description": "subtract given number of nanoseconds"}, "milliseconds": {"types": [":integer"], "description": "subtract given number of milliseconds"}, "years": {"types": [":integer"], "description": "subtract given number of years"}, "months": {"types": [":integer"], "description": "subtract given number of months"}, "weeks": {"types": [":integer"], "description": "subtract given number of weeks"}, "days": {"types": [":integer"], "description": "subtract given number of days"}, "hours": {"types": [":integer"], "description": "subtract given number of hours"}, "minutes": {"types": [":integer"], "description": "subtract given number of minutes"}, "seconds": {"types": [":integer"], "description": "subtract given number of seconds"}})
@builtin("before", arity=1)
def _before(ev, args):
    return _shifted(ev, args[0], -1)


# attribute audit (pyart, hand-verified 2026-11-30): hidden, not implemented: .nanoseconds .milliseconds
@pymeta(args={"date": [":literal", ":pathliteral", ":date"]}, returns=":date",
        doc="get date after given one using interval",
        example=[
            "print now\n; 2021-03-22T11:25:30+01:00\n\nprint after.weeks:2 now\n; 2021-04-05T11:25:42+02:00",
        ],
        attrs={"nanoseconds": {"types": [":integer"], "description": "add given number of nanoseconds"}, "milliseconds": {"types": [":integer"], "description": "add given number of milliseconds"}, "years": {"types": [":integer"], "description": "add given number of years"}, "months": {"types": [":integer"], "description": "add given number of months"}, "weeks": {"types": [":integer"], "description": "add given number of weeks"}, "days": {"types": [":integer"], "description": "add given number of days"}, "hours": {"types": [":integer"], "description": "add given number of hours"}, "minutes": {"types": [":integer"], "description": "add given number of minutes"}, "seconds": {"types": [":integer"], "description": "add given number of seconds"}})
@builtin("after", arity=1)
def _after(ev, args):
    return _shifted(ev, args[0], 1)


# ---------------------------------------------------------------------------
# Dates.nim declarations moved here from misc.py
# ---------------------------------------------------------------------------
def _now_value() -> V.Date:
    import time as _time

    dt = _clock()
    ns = _time.time_ns()
    if os.environ.get("ARTURO_PRETEND_NOW"):
        # a frozen clock: the sub-second part must be frozen too, or `inspect`
        # (which prints `nanosecond`) could never be asserted
        ns = (dt.hour * 3600 + dt.minute * 60 + dt.second) * 1_000_000_000
    value = V.Date(dt)
    value.nanosecond = ns % 1_000_000_000
    return value


@pymeta(args={}, returns=":date",
        doc="get date/time now",
        example=[
            "print now           ; 2020-10-23T14:16:13+02:00\n\ntime: now\ninspect time\n\n; [ :date\n;       hour        : 14 :integer\n;       minute      : 16 :integer\n;       second      : 55 :integer\n;       nanosecond  : 82373000 :integer\n;       day         : 23 :integer\n;       Day         : Friday :string\n;       month       : 10 :integer\n;       Month       : October :string\n;       year        : 2020 :integer\n;       utc         : -7200 :integer\n; ]\n\nprint now\\year      ; 2020",
        ],
        attrs={})
@builtin("now", arity=0)
def _now(ev, args):
    return _now_value()


@pymeta(args={"year": [":integer", ":date"]}, returns=":logical",
        doc="check if given year is a leap year",
        example=[
            "print leap? now     ; false\n\nprint map 2019..2021 => leap? \n; false true false",
        ],
        attrs={})
@impl("leap?")
def _leap(ev, args):
    value = args[0]
    year = value.data.year if value.kind == "date" else to_int(value)
    return V.Logical((year % 4 == 0 and year % 100 != 0) or year % 400 == 0)


@pymeta(args={"date": [":date"]}, returns=":logical",
        doc="check if given date is today",
        example=[
            "print today? now                    ; true\n\nprint today? after.hours: 24 now    ; false",
        ],
        attrs={})
@impl("today?")
def _today_q(ev, args):
    """Check if the given date is today (upstream ``Dates.nim``)."""
    when = _date_of(args[0])
    right_now = _clock()
    return V.Logical((when.year, when.timetuple().tm_yday)
                     == (right_now.year, right_now.timetuple().tm_yday))


# ---------------------------------------------------------------------------
# Pyart extension - no official counterpart (use ``now`` instead)
# ---------------------------------------------------------------------------
@pyword(name="today")
def today() -> V.Date:
    """current date and time (pyart extension; official Arturo has no `today`)"""
    return _now_value()
