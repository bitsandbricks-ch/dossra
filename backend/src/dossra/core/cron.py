"""Ported from Vigildex (bitsandbricks-ch/vigildex, modules/scheduler/cron.py), unchanged.

A small 5-field cron parser (minute hour day-of-month month day-of-week), evaluated in UTC.

Why our own: no cron library is in the dependency tree, and the subset we need is ~150 lines. Supported per field:
``*``, ``n``, ``a-b``, ``*/s``, ``a-b/s``, ``n/s`` (from n to the end), comma lists, and the names ``jan``-``dec`` and
``sun``-``sat``. Day of week is 0-7 (0 and 7 are Sunday). As in Vixie cron, when both day of month and day of week
are restricted, a day matches if *either* matches. No ``@hourly`` shortcuts, seconds, ``L``, ``W`` or ``#``.

Search is field-skipping (month, then day, hour, minute), so ``next_after`` and ``prev_at_or_before`` cost at most a
few thousand steps even across leap years, and a schedule that can never fire (``0 0 30 2 *``) is rejected at parse
time instead of looping.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
DAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
SEARCH_YEARS = 5  # Feb 29 on a given weekday can take up to 28 years; we refuse such rare expressions instead
MAX_LEN = 100


class CronError(ValueError):
    pass


def _value(tok: str, lo: int, hi: int, names: dict[str, int]) -> int:
    t = tok.strip().lower()
    if t in names:
        return names[t]
    if not (t.isascii() and t.isdigit()):
        raise CronError(f"bad value {tok!r}")
    v = int(t)
    if not lo <= v <= hi:
        raise CronError(f"value {v} outside {lo}-{hi}")
    return v


def _field(spec: str, lo: int, hi: int, names: dict[str, int] | None = None) -> frozenset[int]:
    names = names or {}
    out: set[int] = set()
    for part in spec.split(","):
        if not part:
            raise CronError("empty list item")
        rng, _, step_s = part.partition("/")
        step = 1
        if step_s:
            if not (step_s.isascii() and step_s.isdigit()) or int(step_s) < 1:
                raise CronError(f"bad step {step_s!r}")
            step = int(step_s)
        if rng == "*":
            a, b = lo, hi
        elif "-" in rng:
            a_s, b_s = rng.split("-", 1)
            a, b = _value(a_s, lo, hi, names), _value(b_s, lo, hi, names)
            if a > b:
                raise CronError(f"range {rng!r} runs backwards")
        else:
            a = _value(rng, lo, hi, names)
            b = hi if step_s else a
        out.update(range(a, b + 1, step))
    return frozenset(out)


def _minute(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(second=0, microsecond=0)


@dataclass(frozen=True)
class Cron:
    expr: str
    minutes: frozenset[int]
    hours: frozenset[int]
    doms: frozenset[int]
    months: frozenset[int]
    dows: frozenset[int]  # 0 = Sunday
    dom_any: bool
    dow_any: bool

    @classmethod
    def parse(cls, expr: str) -> Cron:
        if not isinstance(expr, str) or len(expr) > MAX_LEN:
            raise CronError("cron expression must be a string of at most 100 characters")
        parts = expr.split()
        if len(parts) != 5:
            raise CronError("cron needs exactly 5 fields: minute hour day-of-month month day-of-week")
        m, h, dom, mon, dow = parts
        dows = _field(dow, 0, 7, DAYS)
        c = cls(" ".join(parts), _field(m, 0, 59), _field(h, 0, 23), _field(dom, 1, 31), _field(mon, 1, 12, MONTHS),
                frozenset(d % 7 for d in dows), dom.startswith("*"), dow.startswith("*"))
        if c.next_after(datetime(2000, 1, 1, tzinfo=UTC)) is None:
            raise CronError("expression never fires")
        return c

    def _day_ok(self, dt: datetime) -> bool:
        dom_ok = dt.day in self.doms
        dow_ok = (dt.isoweekday() % 7) in self.dows
        if self.dom_any or self.dow_any:
            return dom_ok and dow_ok
        return dom_ok or dow_ok

    def matches(self, dt: datetime) -> bool:
        dt = _minute(dt)
        return (dt.month in self.months and self._day_ok(dt) and dt.hour in self.hours and dt.minute in self.minutes)

    def next_after(self, dt: datetime) -> datetime | None:
        """First matching minute strictly after ``dt``. None if there is none within the search horizon."""
        t = _minute(dt) + timedelta(minutes=1)
        limit = t + timedelta(days=366 * SEARCH_YEARS)
        while t < limit:
            if t.month not in self.months:
                t = (t.replace(day=1, hour=0, minute=0) + timedelta(days=32)).replace(day=1)
            elif not self._day_ok(t):
                t = t.replace(hour=0, minute=0) + timedelta(days=1)
            elif t.hour not in self.hours:
                t = t.replace(minute=0) + timedelta(hours=1)
            elif t.minute not in self.minutes:
                t += timedelta(minutes=1)
            else:
                return t
        return None

    def prev_at_or_before(self, dt: datetime) -> datetime | None:
        """Last matching minute at or before ``dt``. None if there is none within the search horizon."""
        t = _minute(dt)
        limit = t - timedelta(days=366 * SEARCH_YEARS)
        while t > limit:
            if t.month not in self.months:
                t = t.replace(day=1, hour=0, minute=0) - timedelta(minutes=1)
            elif not self._day_ok(t):
                t = t.replace(hour=0, minute=0) - timedelta(minutes=1)
            elif t.hour not in self.hours:
                t = t.replace(minute=0) - timedelta(minutes=1)
            elif t.minute not in self.minutes:
                t -= timedelta(minutes=1)
            else:
                return t
        return None
