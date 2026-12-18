import csv
import json
import shutil

from openpyxl import load_workbook

from slaclock.cli import main
from slaclock.tickets import map_columns

from .conftest import ROOT

ARGS = ["--policy", str(ROOT / "examples" / "policy.json"), "--history", str(ROOT / "examples" / "status_changes.csv"),
        "--as-of", "2026-12-18T10:00+05:30", "--tz", "Asia/Kolkata"]


def test_example_report_end_to_end(tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["report", str(ROOT / "examples" / "tickets.csv"), *ARGS, "--out", str(out)]) == 0
    line = capsys.readouterr().out
    assert "240 tickets" in line and "breaches" in line
    wb = load_workbook(out / "sla_report.xlsx")
    assert wb.sheetnames == ["Summary", "Breaches", "At risk", "Tickets", "Data issues"]
    assert wb["Tickets"].max_row == 1 + 2 * 240
    md = (out / "sla_summary.md").read_text(encoding="utf-8")
    assert "| P1 |" in md and "## Largest breaches" in md
    with (out / "sla_tickets.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    assert {r["state"] for r in rows} <= {"met", "breached", "breached (open)", "at risk", "on track", "no target"}


def test_fail_under_gate_and_error_exit_codes(tmp_path, capsys):
    tickets = str(ROOT / "examples" / "tickets.csv")
    assert main(["report", tickets, *ARGS, "--fail-under", "99", "--out", str(tmp_path / "a")]) == 1
    assert "below 99" in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"calendars": {"x": {"hours": {"mon": "09:00-17:00"}}}, "priorities": {}}))
    assert main(["report", tickets, "--policy", str(bad), "--out", str(tmp_path / "b")]) == 2
    assert "priorities" in capsys.readouterr().err


def test_header_variants_and_manual_mapping():
    jira = ["Issue key", "Priority", "Assigned Group", "Created", "Resolved", "Status"]
    m = map_columns(jira)
    assert m["id"] == "Issue key" and m["team"] == "Assigned Group" and m["resolved"] == "Resolved"
    custom = map_columns(["Ref", "Sev", "Opened On"], {"id": "Ref", "priority": "Sev", "created": "Opened On"})
    assert custom == {"id": "Ref", "priority": "Sev", "created": "Opened On"}
