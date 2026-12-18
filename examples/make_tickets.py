"""Generate a synthetic helpdesk export and status-change log for December 2026.

Times are written in UTC, the way most helpdesk exports store them. Some tickets are still open
at the report time and some spend time in 'pending' (waiting on the customer).

    python examples/make_tickets.py --out examples
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

TEAMS = [("Support L1", 55), ("Payments", 25), ("Enterprise", 20)]
PRIOS = [("urgent", 8), ("high", 22), ("normal", 50), ("low", 20)]
SPEED = {"urgent": (25, 200), "high": (50, 500), "normal": (180, 1700), "low": (400, 2600)}   # minutes, wall clock


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="examples")
    ap.add_argument("--tickets", type=int, default=240)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    end = datetime(2026, 12, 18, 4, 30, tzinfo=timezone.utc)          # 10:00 IST on 18 Dec
    rows, history = [], []
    for i in range(a.tickets):
        created = start + timedelta(minutes=rng.randrange(int((end - start).total_seconds() // 60) - 60))
        team = rng.choices([t for t, _ in TEAMS], weights=[w for _, w in TEAMS])[0]
        prio = rng.choices([p for p, _ in PRIOS], weights=[w for _, w in PRIOS])[0]
        fast, slow = SPEED[prio]
        first = created + timedelta(minutes=rng.uniform(5, fast * (3 if rng.random() < 0.12 else 1)))
        resolved = first + timedelta(minutes=rng.uniform(fast, slow * (4 if rng.random() < 0.15 else 1.6)))
        status = "solved"
        if rng.random() < 0.18:
            pause_at = first + (resolved - first) * rng.uniform(0.2, 0.6)
            back = pause_at + timedelta(hours=rng.uniform(2, 30))
            resolved += back - pause_at
            history += [(f"T{1000 + i}", "open", created), (f"T{1000 + i}", "pending", pause_at),
                        (f"T{1000 + i}", "open", back)]
        if first > end:
            first = None
        if resolved > end:
            resolved, status = None, "open"
        rows.append({"Ticket ID": f"T{1000 + i}", "Priority": prio, "Group": team,
                     "Created at": created.strftime("%Y-%m-%d %H:%M"),
                     "First response at": first.strftime("%Y-%m-%d %H:%M") if first else "",
                     "Solved at": resolved.strftime("%Y-%m-%d %H:%M") if resolved else "", "Status": status})
    rows.sort(key=lambda r: r["Created at"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "tickets.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with (out / "status_changes.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["ticket_id", "status", "changed_at"])
        for tid, st, at in sorted(history, key=lambda h: (h[0], h[2])):
            if at <= end:
                w.writerow([tid, st, at.strftime("%Y-%m-%d %H:%M")])
    print(f"wrote {len(rows)} tickets ({sum(r['Status'] == 'open' for r in rows)} open) to {out}/")


if __name__ == "__main__":
    main()
