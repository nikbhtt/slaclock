"""Read helpdesk exports (Zendesk, Freshdesk, Jira Service Management or a plain CSV) into tickets."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FIELDS = {
    "id": ["ticket id", "ticket_id", "id", "ticket", "issue key", "key", "ticket number"],
    "priority": ["priority", "urgency", "severity"],
    "team": ["team", "group", "assignee group", "assigned group", "queue", "department"],
    "created": ["created", "created at", "created_at", "created time", "created date", "opened", "opened at"],
    "first_response": ["first response", "first response at", "first_response_at", "first responded at",
                       "first reply time", "first response time", "first_reply_at"],
    "resolved": ["resolved", "resolved at", "resolved_at", "resolved time", "solved at", "closed at",
                 "closed", "resolution date"],
    "status": ["status", "state"],
}
REQUIRED = ["id", "priority", "created"]
FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d-%m-%Y %H:%M",
           "%b %d, %Y %H:%M", "%d %b %Y %H:%M", "%Y/%m/%d %H:%M"]


class InputError(ValueError):
    """The ticket export cannot be read as given."""


@dataclass
class Ticket:
    id: str
    priority: str
    team: str
    created: datetime
    first_response: datetime | None
    resolved: datetime | None
    status: str
    pauses: list[tuple[datetime, datetime | None]] = field(default_factory=list)


def _norm(h: str) -> str:
    return re.sub(r"[\s_]+", " ", h.strip().lower().replace("[", "").replace("]", ""))


def map_columns(header: list[str], overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Field name -> column name, matched on common export header spellings."""
    norm = {_norm(h): h for h in header}
    out = {}
    for fld, names in FIELDS.items():
        if overrides and fld in overrides:
            if overrides[fld] not in header:
                raise InputError(f"--map {fld}={overrides[fld]}: no such column")
            out[fld] = overrides[fld]
            continue
        for n in names:
            if _norm(n) in norm:
                out[fld] = norm[_norm(n)]
                break
    missing = [f for f in REQUIRED if f not in out]
    if missing:
        raise InputError(f"could not find column(s) for {', '.join(missing)}; "
                         f"columns are: {', '.join(header)} (use --map field=column)")
    return out


def parse_time(value: str, tz: ZoneInfo) -> datetime | None:
    v = (value or "").strip()
    if not v or v.lower() in {"-", "n/a", "na", "null", "none"}:
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        for fmt in FORMATS:
            try:
                dt = datetime.strptime(v, fmt)
                break
            except ValueError:
                continue
        else:
            raise InputError(f"'{value}' is not a date and time this tool can read")
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


def read_tickets(path: str | Path, input_tz: str = "UTC",
                 overrides: dict[str, str] | None = None) -> tuple[list[Ticket], list[str]]:
    """Tickets plus a list of data problems (rows skipped and why)."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"{path}: file not found")
    tz = ZoneInfo(input_tz)
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise InputError(f"{path.name}: empty file")
        cols = map_columns(list(reader.fieldnames), overrides)
        tickets, issues, seen = [], [], set()
        for line, row in enumerate(reader, start=2):
            get = lambda f: (row.get(cols[f]) or "").strip() if f in cols else ""
            tid = get("id")
            try:
                created = parse_time(get("created"), tz)
                first = parse_time(get("first_response"), tz)
                resolved = parse_time(get("resolved"), tz)
            except InputError as exc:
                issues.append(f"line {line} ({tid or 'no id'}): {exc}")
                continue
            if not tid or created is None:
                issues.append(f"line {line}: missing ticket id or created time, skipped")
                continue
            if tid in seen:
                issues.append(f"line {line} ({tid}): duplicate ticket id, later row skipped")
                continue
            if (resolved and resolved < created) or (first and first < created):
                issues.append(f"line {line} ({tid}): a response or resolution is before creation, skipped")
                continue
            seen.add(tid)
            tickets.append(Ticket(tid, get("priority"), get("team") or "(no team)", created, first, resolved,
                                  get("status").lower()))
    if not tickets:
        raise InputError(f"{path.name}: no usable tickets")
    return tickets, issues


def apply_history(tickets: list[Ticket], path: str | Path, pause_statuses: list[str], input_tz: str = "UTC") -> int:
    """Read a status-change log (ticket id, status, changed at) and attach paused intervals. Returns rows used."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"{path}: file not found")
    tz = ZoneInfo(input_tz)
    pause = {s.lower() for s in pause_statuses}
    events: dict[str, list[tuple[datetime, str]]] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        norm = {_norm(h): h for h in reader.fieldnames or []}
        try:
            c_id = next(norm[n] for n in ("ticket id", "ticket", "id", "issue key") if n in norm)
            c_st = next(norm[n] for n in ("status", "to status", "new status", "state") if n in norm)
            c_at = next(norm[n] for n in ("changed at", "changed", "timestamp", "at", "time") if n in norm)
        except StopIteration:
            raise InputError(f"{path.name}: needs ticket id, status and changed at columns") from None
        for row in reader:
            at = parse_time(row[c_at], tz)
            if at:
                events.setdefault(row[c_id].strip(), []).append((at, row[c_st].strip().lower()))
    used = 0
    for t in tickets:
        evs = sorted(events.get(t.id, []))
        start = None
        for at, status in evs:
            used += 1
            if status in pause and start is None:
                start = at
            elif status not in pause and start is not None:
                t.pauses.append((start, at))
                start = None
        if start is not None:
            t.pauses.append((start, None))      # still paused
    return used
