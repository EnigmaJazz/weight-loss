"""Personal records and active days per week (R4): the pure engine and the API."""

from datetime import date, timedelta
from typing import Optional

import httpx
import pytest
from fastapi import FastAPI

import records
from auth import hash_import_key
from database import Database
from models import (
    DayTotal,
    ExerciseEntry,
    HealthImport,
    HealthSample,
    MomentumDayFacts,
    PersonalRecord,
)
from tests.conftest import auth_user_id

TODAY = date(2026, 12, 25)  # a Friday


def _exercise(day: str, minutes: int) -> ExerciseEntry:
    return ExerciseEntry(
        id=1, date=day, time=None, exercise_type="walk",
        duration_min=minutes, created_at="",
    )


def _days(*days: str) -> set[date]:
    return {date.fromisoformat(day) for day in days}


def _streak(rest_days: set[str], *days: str) -> Optional[tuple[int, str]]:
    record = records.longest_streak(_days(*days), rest_days)
    return (record.value, record.date) if record else None


def test_records_take_the_best_value_and_the_earliest_tie() -> None:
    steps = [
        DayTotal("2026-12-20", 8000),
        DayTotal("2026-12-21", 9000),
        DayTotal("2026-12-22", 9000),
        DayTotal("2026-12-26", 20000),  # after today
    ]
    exercise = [
        _exercise("2026-12-13", 50),  # a Sunday
        _exercise("2026-12-14", 30),  # the Monday after it
        _exercise("2026-12-20", 40),
        _exercise("2026-12-26", 300),  # after today
    ]
    assert records.personal_records(
        steps, exercise, _days("2026-12-13", "2026-12-14"), set(), TODAY
    ) == [
        PersonalRecord("most_steps", 9000, "2026-12-21"),
        PersonalRecord("longest_workout", 50, "2026-12-13"),
        PersonalRecord("best_exercise_week", 70, "2026-12-14"),
        PersonalRecord("longest_streak", 2, "2026-12-13"),
    ]


def test_no_data_gives_no_records() -> None:
    assert records.personal_records([], [], set(), set(), TODAY) == []


def test_current_streak_reaches_today() -> None:
    def streak(rest_days: set[str], *days: str) -> int:
        return records.current_streak(_days(*days), rest_days, TODAY)

    assert streak(set()) == 0
    assert streak(set(), "2026-12-24", "2026-12-25") == 2
    assert streak(set(), "2026-12-23", "2026-12-24") == 2, "today is not over"
    assert streak(set(), "2026-12-22", "2026-12-23") == 0, "yesterday was missed"
    assert streak({"2026-12-24"}, "2026-12-22", "2026-12-23") == 2
    assert streak({"2026-12-24", "2026-12-25"}) == 0


def test_streak_ends_at_a_missed_day_but_not_at_a_rest_day() -> None:
    days = ("2026-12-01", "2026-12-02", "2026-12-04", "2026-12-05")
    assert _streak(set(), *days) == (2, "2026-12-01")
    assert _streak({"2026-12-03"}, *days) == (4, "2026-12-01")
    assert _streak(set(), "2026-12-01") is None


def test_active_days_need_a_log_or_a_done_quest() -> None:
    facts = [
        MomentumDayFacts(date="2026-12-21", assigned_quests=3),
        MomentumDayFacts(date="2026-12-22", assigned_quests=3, done_quests=1),
        MomentumDayFacts(date="2026-12-23", log_rows=1),
        MomentumDayFacts(date="2026-12-26", log_rows=1),
    ]
    assert records.active_days(facts, TODAY) == _days("2026-12-22", "2026-12-23")


def test_weeks_start_on_monday_newest_first() -> None:
    days = _days("2026-12-21", "2026-12-25", "2026-12-20", "2026-11-30", "2026-11-29")
    weeks = records.active_weeks(days, TODAY)
    assert [(w.week_start, w.active_days) for w in weeks] == [
        ("2026-12-21", 2),
        ("2026-12-14", 1),
        ("2026-12-07", 0),
        ("2026-11-30", 1),
    ]


@pytest.mark.asyncio
async def test_records_need_a_session(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/records")).status_code == 401


@pytest.mark.asyncio
async def test_records_api_reads_only_the_users_data(
    auth_client: httpx.AsyncClient, app: FastAPI
) -> None:
    db: Database = app.state.db
    today = date.today()
    day = today.isoformat()
    other = db.create_user("other", "hash", "salt")
    for user_id, count in ((auth_user_id(app), 5000), (other.id, 9000)):
        key_hash = hash_import_key(str(user_id))
        db.set_import_key(user_id, key_hash)
        sample = HealthSample("steps", day, 1000, 2000, count)
        assert db.import_health(user_id, key_hash, HealthImport(samples=[sample]))
    resp = await auth_client.post(
        "/api/exercise",
        json={"date": day, "exercise_type": "walk", "duration_min": 25},
    )
    assert resp.status_code in (200, 201)

    body = (await auth_client.get("/api/records")).json()
    monday = (today - timedelta(days=today.weekday())).isoformat()
    assert body["records"] == [
        {"key": "most_steps", "value": 5000, "date": day},
        {"key": "longest_workout", "value": 25, "date": day},
        {"key": "best_exercise_week", "value": 25, "date": monday},
    ]
    assert body["weeks"][0] == {"week_start": monday, "active_days": 1}
    assert len(body["weeks"]) == 4
