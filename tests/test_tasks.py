import datetime as dt
import os
import sys
from pathlib import Path

os.environ["DEMO_TODAY"] = "2026-12-04"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from voicebot import tasks  # noqa: E402


def test_last_working_day():
    assert tasks.last_working_day(2026, 11) == dt.date(2026, 11, 30)   # Monday
    assert tasks.last_working_day(2026, 12) == dt.date(2026, 12, 31)   # Thursday
    assert tasks.last_working_day(2027, 10) == dt.date(2027, 10, 29)   # 31st is a Sunday


def test_dates():
    assert tasks.parse_date("per 1. Februar", future=True) == dt.date(2027, 2, 1)
    assert tasks.parse_date("am 28. November", future=False) == dt.date(2026, 11, 28)
    assert tasks.parse_date("gestern") == dt.date(2026, 12, 3)
    assert tasks.parse_date("le 15 janvier", future=True) == dt.date(2027, 1, 15)
    assert tasks.parse_date("31.02.2027") is None


def test_franchise_deadline_logic():
    up, _ = tasks._result("franchise_change", {"direction": "up"}, "de")
    down, ok = tasks._result("franchise_change", {"direction": "down"}, "de")
    assert "31.12.2026" in up and not ok and "2028" in down


def test_question_vs_task():
    assert tasks.is_ask("Bis wann muss ich kündigen, wenn ich wechseln will?")
    assert tasks.is_ask("Lohnt sich für mich das Telmed-Modell?")
    assert not tasks.is_ask("Ich möchte meine Franchise erhöhen")
    assert not tasks.is_ask("Wie kann ich meine Zusatzversicherung kündigen?")


def test_no_personal_data_fields():
    for t in tasks.TASKS.values():
        assert not {"customer_number", "birthdate", "iban", "street"} & set(t["fields"])
