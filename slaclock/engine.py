"""Evaluate each ticket against its SLA and summarise compliance."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from statistics import median

from .calendar import Calendar
from .policy import Policy
from .tickets import Ticket

MET, BREACHED, OPEN_BREACHED, AT_RISK, ON_TRACK, NO_TARGET = (
    "met", "breached", "breached (open)", "at risk", "on track", "no target")


@dataclass
class Clock:
    metric: str                 # "first response" or "resolution"
    target: float | None        # business minutes
    elapsed: float              # business minutes, pauses excluded
    paused: float               # business minutes spent paused
    due: datetime | None
    state: str

    @property
    def over_by(self) -> float:
        return max(0.0, self.elapsed - self.target) if self.target is not None else 0.0

    @property
    def left(self) -> float | None:
        return None if self.target is None else self.target - self.elapsed


@dataclass
class Result:
    ticket: Ticket
    priority: str               # the policy's priority name, e.g. P1 for 'urgent'
    calendar: str
    response: Clock
    resolution: Clock


def _paused_minutes(cal: Calendar, t: Ticket, until: datetime) -> float:
    total = 0.0
    for start, end in t.pauses:
        end = min(end or until, until)
        start = max(start, t.created)
        if end > start:
            total += cal.business_minutes(start, end)
    return total


def _clock(metric: str, cal: Calendar, t: Ticket, target: float | None, done: datetime | None,
           as_of: datetime, pausable: bool, share: float) -> Clock:
    end = done or as_of
    paused = _paused_minutes(cal, t, end) if pausable else 0.0
    elapsed = max(0.0, cal.business_minutes(t.created, end) - paused)
    if target is None:
        return Clock(metric, None, elapsed, paused, None, NO_TARGET)
    due = cal.add_minutes(t.created, target + paused)
    if done:
        state = MET if elapsed <= target else BREACHED
    elif elapsed > target:
        state = OPEN_BREACHED
    elif elapsed >= share * target:
        state = AT_RISK
    else:
        state = ON_TRACK
    return Clock(metric, target, elapsed, paused, due, state)


def evaluate(tickets: list[Ticket], policy: Policy, as_of: datetime) -> tuple[list[Result], list[str]]:
    results, issues = [], []
    for t in tickets:
        target = policy.target_for(t.priority)
        if target is None:
            issues.append(f"{t.id}: priority '{t.priority}' has no SLA target, left out")
            continue
        if t.created > as_of:
            issues.append(f"{t.id}: created after the report time, left out")
            continue
        cal = policy.calendar_for(target, t.team)
        # A ticket solved without a separate first reply counts the solve as its first response.
        first = t.first_response or t.resolved
        resolved = t.resolved if t.resolved and t.resolved <= as_of else None
        first = first if first and first <= as_of else None
        results.append(Result(
            t, target.priority, cal.name,
            _clock("first response", cal, t, target.first_response, first, as_of, False, policy.at_risk_share),
            _clock("resolution", cal, t, target.resolution, resolved, as_of, True, policy.at_risk_share)))
    return results, issues


def _rate(clocks: list[Clock]) -> float | None:
    judged = [c for c in clocks if c.state in (MET, BREACHED, OPEN_BREACHED)]
    return None if not judged else sum(c.state == MET for c in judged) / len(judged)


def summarise(results: list[Result], key) -> list[dict]:
    groups: dict[str, list[Result]] = {}
    for r in results:
        groups.setdefault(key(r), []).append(r)
    rows = []
    for name in sorted(groups):
        rs = groups[name]
        resp_done = [r.response.elapsed for r in rs if r.response.state in (MET, BREACHED)]
        res_done = [r.resolution.elapsed for r in rs if r.resolution.state in (MET, BREACHED)]
        rows.append({
            "group": name,
            "tickets": len(rs),
            "open": sum(r.ticket.resolved is None for r in rs),
            "response_compliance": _rate([r.response for r in rs]),
            "resolution_compliance": _rate([r.resolution for r in rs]),
            "breaches": sum(c.state in (BREACHED, OPEN_BREACHED) for r in rs for c in (r.response, r.resolution)),
            "at_risk": sum(r.resolution.state == AT_RISK or r.response.state == AT_RISK for r in rs),
            "median_response_min": round(median(resp_done), 1) if resp_done else None,
            "median_resolution_min": round(median(res_done), 1) if res_done else None,
        })
    return rows


def breaches(results: list[Result]) -> list[tuple[Result, Clock]]:
    out = [(r, c) for r in results for c in (r.response, r.resolution) if c.state in (BREACHED, OPEN_BREACHED)]
    return sorted(out, key=lambda rc: (-rc[1].over_by, rc[0].ticket.id))


def at_risk(results: list[Result]) -> list[tuple[Result, Clock]]:
    out = [(r, c) for r in results for c in (r.response, r.resolution) if c.state == AT_RISK]
    return sorted(out, key=lambda rc: (rc[1].left, rc[0].ticket.id))
