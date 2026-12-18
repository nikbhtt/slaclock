"""SLA policy: targets per priority, calendars per team or priority, and statuses that pause the clock."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .calendar import Calendar, CalendarError


@dataclass
class Target:
    priority: str
    first_response: float | None      # business minutes
    resolution: float | None
    calendar: str | None = None
    aliases: list[str] = field(default_factory=list)


@dataclass
class Policy:
    calendars: dict[str, Calendar]
    default_calendar: str
    teams: dict[str, str]
    targets: dict[str, Target]
    pause_statuses: list[str]
    at_risk_share: float = 0.8

    def target_for(self, priority: str) -> Target | None:
        p = priority.strip().lower()
        for t in self.targets.values():
            if p == t.priority.lower() or p in (a.lower() for a in t.aliases):
                return t
        return None

    def calendar_for(self, target: Target, team: str) -> Calendar:
        name = target.calendar or self.teams.get(team) or self.default_calendar
        return self.calendars[name]


def _minutes(value, where: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    v = str(value).strip().lower()
    for suffix, mult in (("m", 1), ("h", 60), ("d", 480)):     # 1d = one 8-hour business day
        if v.endswith(suffix) and v[:-1].replace(".", "", 1).isdigit():
            return float(v[:-1]) * mult
    raise CalendarError(f"{where}: '{value}' is not a duration like 30m, 4h or 2d")


def load_policy(path: str | Path) -> Policy:
    path = Path(path)
    if not path.is_file():
        raise CalendarError(f"{path}: file not found")
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CalendarError(f"{path.name}: not valid JSON ({exc.msg} at line {exc.lineno})") from exc
    calendars = {n: Calendar.from_dict(n, c) for n, c in (spec.get("calendars") or {}).items()}
    if not calendars:
        raise CalendarError(f"{path.name}: define at least one calendar")
    default = spec.get("default_calendar") or next(iter(calendars))
    teams = spec.get("teams", {})
    targets = {}
    for prio, t in (spec.get("priorities") or {}).items():
        cal = t.get("calendar")
        if cal and cal not in calendars:
            raise CalendarError(f"priority {prio}: unknown calendar '{cal}'")
        targets[prio] = Target(prio, _minutes(t.get("first_response"), f"priority {prio}"),
                               _minutes(t.get("resolution"), f"priority {prio}"), cal, t.get("aliases", []))
    if not targets:
        raise CalendarError(f"{path.name}: define SLA targets under 'priorities'")
    for team, cal in teams.items():
        if cal not in calendars:
            raise CalendarError(f"team {team}: unknown calendar '{cal}'")
    if default not in calendars:
        raise CalendarError(f"default calendar '{default}' is not defined")
    share = float(spec.get("at_risk_share", 0.8))
    if not 0 < share < 1:
        raise CalendarError("at_risk_share must be between 0 and 1")
    return Policy(calendars, default, teams, targets, spec.get("pause_statuses", []), share)
