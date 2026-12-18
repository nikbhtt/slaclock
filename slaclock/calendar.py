"""Business-hours calendars: count working minutes between two instants and add working minutes to one.

A calendar has a time zone, opening hours per weekday and a list of holidays. Everything is computed
in the calendar's local time, so a ticket logged at 18:30 UTC on a Friday counts from Monday 09:00
for an India team, but immediately for a 24x7 calendar.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class CalendarError(ValueError):
    """The calendar definition is invalid."""


@dataclass
class Calendar:
    name: str
    tz: ZoneInfo
    hours: dict[int, list[tuple[time, time]]]          # weekday -> list of (open, close)
    holidays: set[date] = field(default_factory=set)

    @classmethod
    def from_dict(cls, name: str, spec: dict) -> "Calendar":
        try:
            tz = ZoneInfo(spec.get("timezone", "UTC"))
        except Exception as exc:  # ZoneInfoNotFoundError or a bad key
            raise CalendarError(f"calendar '{name}': unknown timezone {spec.get('timezone')!r}") from exc
        if spec.get("always_open"):
            hours = {d: [(time(0), time(0))] for d in range(7)}   # (0,0) means the whole day
        else:
            hours = {}
            for key, value in (spec.get("hours") or {}).items():
                days = _day_range(key, name)
                windows = _windows(value, name)
                for d in days:
                    hours[d] = windows
            if not hours:
                raise CalendarError(f"calendar '{name}': no opening hours given")
        holidays = set()
        for h in spec.get("holidays", []):
            try:
                holidays.add(date.fromisoformat(h))
            except ValueError as exc:
                raise CalendarError(f"calendar '{name}': holiday {h!r} is not a YYYY-MM-DD date") from exc
        return cls(name, tz, hours, holidays)

    def _day_windows(self, day: date) -> list[tuple[datetime, datetime]]:
        if day in self.holidays:
            return []
        out = []
        for start, end in self.hours.get(day.weekday(), []):
            s = datetime.combine(day, start, self.tz)
            e = datetime.combine(day + timedelta(days=1), time(0), self.tz) if end == time(0) else datetime.combine(day, end, self.tz)
            out.append((s, e))
        return out

    def business_minutes(self, start: datetime, end: datetime) -> float:
        """Working minutes between two aware datetimes (0 if end is before start)."""
        if end <= start:
            return 0.0
        s, e = start.astimezone(self.tz), end.astimezone(self.tz)
        total = 0.0
        day = s.date()
        while day <= e.date():
            for ws, we in self._day_windows(day):
                lo, hi = max(ws, s), min(we, e)
                if hi > lo:
                    total += (hi - lo).total_seconds() / 60
            day += timedelta(days=1)
        return total

    def add_minutes(self, start: datetime, minutes: float, max_days: int = 400) -> datetime:
        """The instant when `minutes` working minutes have passed after `start`."""
        s = start.astimezone(self.tz)
        left = float(minutes)
        day = s.date()
        for _ in range(max_days):
            for ws, we in self._day_windows(day):
                lo = max(ws, s)
                if we <= lo:
                    continue
                avail = (we - lo).total_seconds() / 60
                if left <= avail:
                    return lo + timedelta(minutes=left)
                left -= avail
            day += timedelta(days=1)
        raise CalendarError(f"calendar '{self.name}': no working time found within {max_days} days")


def _day_range(key: str, name: str) -> list[int]:
    key = key.strip().lower()
    try:
        if "-" in key:
            a, b = (DAYS.index(k.strip()[:3]) for k in key.split("-", 1))
            return list(range(a, b + 1)) if a <= b else list(range(a, 7)) + list(range(0, b + 1))
        return [DAYS.index(key[:3])]
    except ValueError as exc:
        raise CalendarError(f"calendar '{name}': '{key}' is not a weekday or range like mon-fri") from exc


def _windows(value, name: str) -> list[tuple[time, time]]:
    items = value if isinstance(value, list) else [value]
    out = []
    for item in items:
        try:
            a, b = (time.fromisoformat(p.strip()) for p in str(item).split("-", 1))
        except ValueError as exc:
            raise CalendarError(f"calendar '{name}': '{item}' is not a window like 09:00-18:00") from exc
        if b != time(0) and b <= a:
            raise CalendarError(f"calendar '{name}': window '{item}' ends before it starts")
        out.append((a, b))
    return sorted(out)
