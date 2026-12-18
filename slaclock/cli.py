"""slaclock: helpdesk SLA report in business hours.

    slaclock report tickets.csv --policy sla.json --history status_changes.csv \
        --as-of 2026-12-18T10:00+05:30 --tz Asia/Kolkata --out out/
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import __version__
from .calendar import CalendarError
from .engine import at_risk, breaches, evaluate, summarise
from .policy import load_policy
from .report import markdown, write_csv, write_excel
from .tickets import InputError, apply_history, parse_time, read_tickets


def _overrides(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items:
        if "=" not in item:
            raise InputError(f"--map '{item}' must look like field=column")
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def cmd_report(a) -> int:
    tz = ZoneInfo(a.tz)
    policy = load_policy(a.policy)
    tickets, issues = read_tickets(a.tickets, a.input_tz, _overrides(a.map))
    if a.history:
        apply_history(tickets, a.history, policy.pause_statuses, a.input_tz)
    as_of = parse_time(a.as_of, tz) if a.as_of else datetime.now(tz)
    results, more = evaluate(tickets, policy, as_of)
    issues += more
    if not results:
        raise InputError("no tickets matched an SLA target; check the priority names in the policy")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    write_excel(out / "sla_report.xlsx", results, issues, tz, as_of)
    (out / "sla_summary.md").write_text(markdown(results, issues, tz, as_of), encoding="utf-8")
    write_csv(out / "sla_tickets.csv", results, tz)
    overall = summarise(results, lambda r: "all")[0]
    rc = overall["resolution_compliance"]
    print(f"{overall['tickets']} tickets | first response met {overall['response_compliance']:.1%} | "
          f"resolution met {rc:.1%} | {len(breaches(results))} breaches | {len(at_risk(results))} at risk | "
          f"{len(issues)} data issues | report in {out}/")
    if a.fail_under is not None and rc is not None and rc * 100 < a.fail_under:
        print(f"slaclock: resolution compliance {rc:.1%} is below {a.fail_under}%", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="slaclock", description="Helpdesk SLA report in business hours")
    p.add_argument("--version", action="version", version=f"slaclock {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="evaluate tickets against the SLA policy and write the report")
    r.add_argument("tickets", help="ticket export CSV")
    r.add_argument("--policy", required=True, help="SLA policy JSON (calendars, targets, pause statuses)")
    r.add_argument("--history", help="status-change CSV (ticket id, status, changed at) for paused time")
    r.add_argument("--as-of", help="report time, e.g. 2026-12-18T10:00+05:30 (default: now)")
    r.add_argument("--tz", default="UTC", help="time zone for dates shown in the report")
    r.add_argument("--input-tz", default="UTC", help="time zone of export times that carry no offset")
    r.add_argument("--map", action="append", default=[], help="column override, e.g. created='Opened On'")
    r.add_argument("--fail-under", type=float, help="exit 1 if resolution compliance is below this percent")
    r.add_argument("--out", default="out")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return cmd_report(args)
    except (InputError, CalendarError, ZoneInfoNotFoundError, OSError) as exc:
        print(f"slaclock: {exc}", file=sys.stderr)
        return 2
