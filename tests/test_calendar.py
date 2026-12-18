from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from slaclock.calendar import Calendar, CalendarError

IST = ZoneInfo("Asia/Kolkata")
CAL = Calendar.from_dict("india", {"timezone": "Asia/Kolkata", "hours": {"mon-fri": "09:00-18:00"},
                                   "holidays": ["2026-12-25"]})


def ist(*a):
    return datetime(*a, tzinfo=IST)


def test_weekend_is_not_counted():
    # Friday 17:00 to Monday 10:00 = 1h Friday + 1h Monday
    assert CAL.business_minutes(ist(2026, 12, 11, 17, 0), ist(2026, 12, 14, 10, 0)) == 120


def test_holiday_is_not_counted():
    # Thursday 24 Dec 17:00 to Monday 28 Dec 09:30: 25 Dec is a holiday, then the weekend
    assert CAL.business_minutes(ist(2026, 12, 24, 17, 0), ist(2026, 12, 28, 9, 30)) == 90


def test_after_hours_ticket_starts_next_working_morning():
    due = CAL.add_minutes(ist(2026, 12, 11, 19, 30), 60)        # Friday evening
    assert due == ist(2026, 12, 14, 10, 0)                       # Monday 10:00


def test_add_then_count_round_trip():
    start = ist(2026, 12, 9, 15, 20)
    due = CAL.add_minutes(start, 3 * 480 + 17)
    assert CAL.business_minutes(start, due) == pytest.approx(3 * 480 + 17)


def test_utc_times_are_converted_to_the_calendar_zone():
    # 03:30 UTC = 09:00 IST, 05:30 UTC = 11:00 IST
    utc = ZoneInfo("UTC")
    assert CAL.business_minutes(datetime(2026, 12, 9, 3, 30, tzinfo=utc), datetime(2026, 12, 9, 5, 30, tzinfo=utc)) == 120


def test_always_open_and_split_shifts():
    always = Calendar.from_dict("24x7", {"always_open": True})
    assert always.business_minutes(ist(2026, 12, 12, 23, 0), ist(2026, 12, 13, 1, 0)) == 120
    split = Calendar.from_dict("split", {"timezone": "UTC", "hours": {"mon": ["09:00-12:00", "13:00-17:00"]}})
    utc = ZoneInfo("UTC")
    assert split.business_minutes(datetime(2026, 12, 14, 11, 0, tzinfo=utc), datetime(2026, 12, 14, 14, 0, tzinfo=utc)) == 120


@pytest.mark.parametrize("spec, msg", [
    ({"timezone": "Mars/Base", "hours": {"mon": "09:00-17:00"}}, "unknown timezone"),
    ({"hours": {"funday": "09:00-17:00"}}, "not a weekday"),
    ({"hours": {"mon": "18:00-09:00"}}, "ends before it starts"),
    ({"hours": {}}, "no opening hours"),
    ({"hours": {"mon": "09:00-17:00"}, "holidays": ["25/12/2026"]}, "YYYY-MM-DD"),
])
def test_bad_calendars_are_rejected(spec, msg):
    with pytest.raises(CalendarError, match=msg):
        Calendar.from_dict("x", spec)
