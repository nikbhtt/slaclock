# slaclock

[![CI](https://github.com/nikbhtt/slaclock/actions/workflows/ci.yml/badge.svg)](https://github.com/nikbhtt/slaclock/actions/workflows/ci.yml)

Helpdesk SLA reporting in **business hours**. Give it a ticket export from Zendesk, Freshdesk, Jira Service Management or any CSV, plus a small JSON policy, and it tells you which tickets breached their first-response and resolution targets, which open tickets are about to, and how each priority and team is doing. The report comes out as an Excel workbook, a Markdown summary and a per-ticket CSV.

## The problem

Most helpdesk exports give wall-clock times. SLAs are agreed in business hours: a ticket logged at 7 pm on a Friday is not late on Saturday morning, and Christmas Day does not count. Different teams also keep different hours (an India support desk, a US enterprise desk, a 24x7 payments line), urgent tickets often run on a 24x7 clock, and time spent waiting on the customer should stop the resolution clock. Doing this in a spreadsheet each month is slow and easy to get wrong.

## What it does

- **Calendars:** per-team or per-priority working hours, in each team's own time zone, with holidays, split shifts, Saturday half-days and an always-open option.
- **Targets:** first response and resolution per priority, written as `30m`, `4h` or `2d` (one day is eight business hours). Priority aliases map `urgent`, `high` and similar values onto P1 to P4.
- **Paused time:** an optional status-change log removes time spent in statuses such as `pending` or `waiting on customer` from the resolution clock, and moves the due time out by the same amount.
- **States:** each clock is `met`, `breached`, `breached (open)`, `at risk` (open and past 80% of its target, configurable) or `on track`.
- **Reports:** compliance by priority and by team, median business minutes, the largest breaches, open tickets at risk sorted by time left, and a list of data problems (duplicate ids, unreadable dates, a reply before creation, priorities with no target) instead of silently dropping rows.
- **CI gate:** `--fail-under 95` exits 1 when resolution compliance falls below 95%.

## Quick start

```bash
pip install -e .
slaclock report examples/tickets.csv --policy examples/policy.json \
    --history examples/status_changes.csv --as-of 2026-12-18T10:00+05:30 --tz Asia/Kolkata --out out
```

```text
240 tickets | first response met 98.3% | resolution met 91.8% | 22 breaches | 1 at risk | 0 data issues | report in out/
```

`out/sla_summary.md` (excerpt):

| Group | Tickets | Open | First response met | Resolution met | Breaches | At risk |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P1 | 19 | 0 | 94.7% | 47.4% | 11 | 0 |
| P2 | 64 | 4 | 95.3% | 91.9% | 8 | 0 |
| P3 | 122 | 12 | 100.0% | 98.2% | 2 | 1 |
| P4 | 35 | 6 | 100.0% | 96.6% | 1 | 0 |

The example data is synthetic, made by `examples/make_tickets.py`: 240 tickets for three teams in December 2026, 22 still open, some with time in `pending`. In this sample the 4-hour, 24x7 target for P1 is the clear problem.

`out/sla_report.xlsx` has the sheets Summary, Breaches, At risk, Tickets and Data issues, with filters, frozen headers, and compliance below 90% shaded.

## The policy file

```json
{
  "calendars": {
    "india":   {"timezone": "Asia/Kolkata", "hours": {"mon-fri": "09:00-18:00", "sat": "10:00-14:00"},
                "holidays": ["2026-12-25", "2027-01-01", "2027-01-26"]},
    "us-east": {"timezone": "America/New_York", "hours": {"mon-fri": "08:00-17:00"}},
    "24x7":    {"always_open": true}
  },
  "default_calendar": "india",
  "teams": {"Enterprise": "us-east"},
  "priorities": {
    "P1": {"first_response": "30m", "resolution": "4h", "calendar": "24x7", "aliases": ["urgent"]},
    "P2": {"first_response": "1h", "resolution": "8h", "aliases": ["high"]}
  },
  "pause_statuses": ["pending", "on hold", "waiting on customer"],
  "at_risk_share": 0.8
}
```

A priority's own calendar wins over the team's calendar, which wins over the default calendar.

## Input

Column names are matched on common export spellings (`Ticket ID`, `Issue key`, `Created at`, `Created time`, `Solved at`, `Resolved`, `Group`, `Assigned Group` and so on). Use `--map created="Opened On"` for anything else. Times without an offset are read in `--input-tz` (default UTC). A ticket solved without a separate reply counts the solve as its first response.

## Design choices

- **Exact calendar arithmetic, no sampling.** Working time is counted window by window in the calendar's own time zone using `zoneinfo`, so time-zone offsets and holidays are handled exactly, and adding then counting the same minutes round-trips in the tests.
- **Pauses stop only the resolution clock.** First response is about acknowledging the customer, so waiting on them does not excuse a late first reply.
- **Bad rows are reported, not hidden.** Every skipped row and every priority without a target appears in the report with its line number.
- **One small dependency.** Only `openpyxl`, for the workbook.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

19 tests cover weekends, holidays, after-hours tickets, time-zone conversion, split shifts and 24x7 calendars, invalid calendars, every SLA state, paused time and the moved due date, the solve-as-first-response rule, data-problem reporting, compliance maths, header detection, the end-to-end Excel report, and the CI gate's exit codes.

## License

MIT
