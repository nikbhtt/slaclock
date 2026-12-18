from datetime import datetime
from zoneinfo import ZoneInfo

from slaclock.engine import AT_RISK, BREACHED, MET, ON_TRACK, OPEN_BREACHED, evaluate, summarise
from slaclock.policy import load_policy
from slaclock.tickets import apply_history, read_tickets

IST = ZoneInfo("Asia/Kolkata")
HEADER = "Ticket ID,Priority,Group,Created at,First response at,Solved at,Status\n"
AS_OF = datetime(2026, 12, 16, 15, 0, tzinfo=IST)


def _run(write, policy_file, rows, history=None):
    policy = load_policy(policy_file)
    tickets, issues = read_tickets(write("t.csv", HEADER + rows), input_tz="Asia/Kolkata")
    if history:
        apply_history(tickets, write("h.csv", history), policy.pause_statuses, "Asia/Kolkata")
    results, more = evaluate(tickets, policy, AS_OF)
    return {r.ticket.id: r for r in results}, issues + more


def test_each_state_is_assigned(write, policy_file):
    rows = ("A,normal,L1,2026-12-14 10:00,2026-12-14 11:00,2026-12-14 16:00,solved\n"    # met: 6h of 8h
            "B,normal,L1,2026-12-14 10:00,2026-12-14 13:30,2026-12-15 12:00,solved\n"    # response 3.5h > 2h; resolution 11h > 8h
            "C,normal,L1,2026-12-15 10:00,2026-12-15 10:30,,open\n"                     # 14h elapsed > 8h: open breach
            "D,normal,L1,2026-12-16 09:15,2026-12-16 09:30,,open\n"                     # 5h45m of 8h: on track
            "E,normal,L1,2026-12-15 17:30,2026-12-15 17:40,,open\n"                     # 30m + 6h = 6h30m >= 6h24m: at risk
            "F,urgent,Payments,2026-12-16 08:00,2026-12-16 08:20,,open\n")              # 24x7: 7h > 4h
    res, _ = _run(write, policy_file, rows)
    assert (res["A"].response.state, res["A"].resolution.state) == (MET, MET)
    assert (res["B"].response.state, res["B"].resolution.state) == (BREACHED, BREACHED)
    assert res["B"].resolution.over_by == 180
    assert res["C"].resolution.state == OPEN_BREACHED
    assert res["D"].resolution.state == ON_TRACK
    assert res["E"].resolution.state == AT_RISK
    assert res["F"].priority == "P1" and res["F"].calendar == "24x7"
    assert res["F"].resolution.state == OPEN_BREACHED


def test_pending_time_pauses_resolution_but_not_first_response(write, policy_file):
    rows = "G,normal,L1,2026-12-14 10:00,2026-12-14 10:30,2026-12-15 15:00,solved\n"   # 14h raw
    history = ("ticket_id,status,changed_at\nG,open,2026-12-14 10:00\nG,pending,2026-12-14 12:00\n"
               "G,open,2026-12-15 11:00\n")                                              # 8h paused
    res, _ = _run(write, policy_file, rows, history)
    g = res["G"]
    assert g.resolution.paused == 480
    assert g.resolution.elapsed == 360 and g.resolution.state == MET
    assert g.response.paused == 0 and g.response.state == MET
    # the due time moves out by the paused business time
    assert g.resolution.due == datetime(2026, 12, 15, 17, 0, tzinfo=IST)    # 8h target + 8h paused


def test_solved_without_reply_counts_solve_as_first_response(write, policy_file):
    res, _ = _run(write, policy_file, "H,normal,L1,2026-12-14 10:00,,2026-12-14 11:00,solved\n")
    assert res["H"].response.elapsed == 60 and res["H"].response.state == MET


def test_unknown_priority_and_bad_rows_are_reported_not_counted(write, policy_file):
    rows = ("I,P9,L1,2026-12-14 10:00,,,open\n"
            "J,normal,L1,2026-12-14 10:00,2026-12-14 09:00,,open\n"
            "K,normal,L1,yesterday,,,open\n"
            "L,normal,L1,2026-12-14 10:00,,,open\n"
            "L,normal,L1,2026-12-14 11:00,,,open\n")
    res, issues = _run(write, policy_file, rows)
    assert set(res) == {"L"}
    text = " | ".join(issues)
    assert "'P9' has no SLA target" in text and "before creation" in text
    assert "not a date" in text and "duplicate ticket id" in text


def test_summary_compliance_by_priority(write, policy_file):
    rows = ("A,normal,L1,2026-12-14 10:00,2026-12-14 11:00,2026-12-14 16:00,solved\n"
            "B,normal,L1,2026-12-14 10:00,2026-12-14 13:30,2026-12-15 12:00,solved\n"
            "D,normal,L1,2026-12-16 09:15,2026-12-16 09:30,,open\n")
    res, _ = _run(write, policy_file, rows)
    [s] = summarise(list(res.values()), lambda r: r.priority)
    assert s["group"] == "P3" and s["tickets"] == 3 and s["open"] == 1
    assert s["resolution_compliance"] == 0.5          # open on-track tickets are not judged yet
    assert s["breaches"] == 2
