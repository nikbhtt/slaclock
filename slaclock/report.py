"""Write the SLA report as Excel, Markdown and CSV."""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .engine import Result, at_risk, breaches, summarise

SUMMARY_COLS = [("group", "Group"), ("tickets", "Tickets"), ("open", "Open"),
                ("response_compliance", "First response met"), ("resolution_compliance", "Resolution met"),
                ("breaches", "Breaches"), ("at_risk", "At risk"),
                ("median_response_min", "Median response (business min)"),
                ("median_resolution_min", "Median resolution (business min)")]
DETAIL_COLS = ["ticket", "priority", "team", "calendar", "created", "metric", "target_min", "elapsed_min",
               "paused_min", "due", "state", "over_by_min", "left_min"]


def hm(minutes: float | None) -> str:
    if minutes is None:
        return ""
    m = int(round(minutes))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def _ts(dt: datetime | None, tz) -> str:
    return dt.astimezone(tz).strftime("%Y-%m-%d %H:%M") if dt else ""


def detail_rows(pairs, tz) -> list[dict]:
    rows = []
    for r, c in pairs:
        t = r.ticket
        rows.append({"ticket": t.id, "priority": r.priority, "team": t.team, "calendar": r.calendar,
                     "created": _ts(t.created, tz), "metric": c.metric, "target_min": c.target,
                     "elapsed_min": round(c.elapsed, 1), "paused_min": round(c.paused, 1), "due": _ts(c.due, tz),
                     "state": c.state, "over_by_min": round(c.over_by, 1),
                     "left_min": None if c.left is None else round(c.left, 1)})
    return rows


def _sheet(ws, header: list[str], rows: list[list], pct_cols: tuple[int, ...] = ()) -> None:
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(rows) + 1}"
    for i, h in enumerate(header, start=1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows if r[i - 1] is not None])
        ws.column_dimensions[get_column_letter(i)].width = min(48, width + 2)
    for col in pct_cols:
        letter = get_column_letter(col)
        rng = f"{letter}2:{letter}{max(2, len(rows) + 1)}"
        for r in range(2, len(rows) + 2):
            ws[f"{letter}{r}"].number_format = "0.0%"
        ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0.9"],
                                                      fill=PatternFill("solid", fgColor="F8CBAD")))


def write_excel(path: Path, results: list[Result], issues: list[str], tz, as_of: datetime) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([f"SLA report as of {_ts(as_of, tz)} ({tz.key})"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for title, key in (("By priority", lambda r: r.priority), ("By team", lambda r: r.ticket.team),
                       ("Overall", lambda r: "All tickets")):
        ws.append([title])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
        start = ws.max_row + 1
        ws.append([h for _, h in SUMMARY_COLS])
        for cell in ws[start]:
            cell.font = Font(bold=True)
        for row in summarise(results, key):
            ws.append([row[k] for k, _ in SUMMARY_COLS])
            for col in (4, 5):
                ws.cell(ws.max_row, col).number_format = "0.0%"
        for col in ("D", "E"):
            ws.conditional_formatting.add(f"{col}{start + 1}:{col}{ws.max_row}", CellIsRule(
                operator="lessThan", formula=["0.9"], fill=PatternFill("solid", fgColor="F8CBAD")))
        ws.append([])
    for i, w in enumerate([22, 9, 7, 18, 15, 10, 9, 30, 32], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for name, pairs in (("Breaches", breaches(results)), ("At risk", at_risk(results)),
                        ("Tickets", [(r, c) for r in results for c in (r.response, r.resolution)])):
        rows = detail_rows(pairs, tz)
        _sheet(wb.create_sheet(name), DETAIL_COLS, [[r[c] for c in DETAIL_COLS] for r in rows])
    _sheet(wb.create_sheet("Data issues"), ["issue"], [[i] for i in issues])
    wb.save(path)


def markdown(results: list[Result], issues: list[str], tz, as_of: datetime, top: int = 10) -> str:
    pct = lambda v: "-" if v is None else f"{v:.1%}"
    out = [f"# SLA report as of {_ts(as_of, tz)} ({tz.key})", ""]
    for title, key in (("By priority", lambda r: r.priority), ("By team", lambda r: r.ticket.team)):
        out += [f"## {title}", "", "| Group | Tickets | Open | First response met | Resolution met | Breaches | At risk |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for s in summarise(results, key):
            out.append(f"| {s['group']} | {s['tickets']} | {s['open']} | {pct(s['response_compliance'])} | "
                       f"{pct(s['resolution_compliance'])} | {s['breaches']} | {s['at_risk']} |")
        out.append("")
    risky = at_risk(results)
    out += [f"## At risk now ({len(risky)})", ""]
    for r, c in risky[:top]:
        out.append(f"- {r.ticket.id} ({r.priority}, {r.ticket.team}): {c.metric} due {_ts(c.due, tz)}, "
                   f"{hm(c.left)} of business time left")
    worst = breaches(results)
    out += ["", f"## Largest breaches ({len(worst)})", ""]
    for r, c in worst[:top]:
        out.append(f"- {r.ticket.id} ({r.priority}, {r.ticket.team}): {c.metric} over by {hm(c.over_by)} "
                   f"({c.state})")
    if issues:
        out += ["", f"## Data issues ({len(issues)})", ""] + [f"- {i}" for i in issues]
    return "\n".join(out) + "\n"


def write_csv(path: Path, results: list[Result], tz) -> None:
    rows = detail_rows([(r, c) for r in results for c in (r.response, r.resolution)], tz)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DETAIL_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
