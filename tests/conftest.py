import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

POLICY = {
    "calendars": {
        "india": {"timezone": "Asia/Kolkata", "hours": {"mon-fri": "09:00-18:00"}, "holidays": ["2026-12-25"]},
        "24x7": {"always_open": True},
    },
    "default_calendar": "india",
    "priorities": {
        "P1": {"first_response": "30m", "resolution": "4h", "calendar": "24x7", "aliases": ["urgent"]},
        "P3": {"first_response": "2h", "resolution": "1d", "aliases": ["normal"]},
    },
    "pause_statuses": ["pending"],
    "at_risk_share": 0.8,
}


@pytest.fixture
def policy_file(tmp_path):
    p = tmp_path / "policy.json"
    p.write_text(json.dumps(POLICY), encoding="utf-8")
    return p


@pytest.fixture
def write(tmp_path):
    def _write(name: str, text: str) -> Path:
        p = tmp_path / name
        p.write_text(text, encoding="utf-8")
        return p
    return _write
