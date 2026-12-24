"""Recovery quest (R3): when it appears, what it replaces, and the API."""

from datetime import date, timedelta
from typing import Optional

import pytest

import quests
import rest
from models import AppSettings, QuestDetectionFacts
from tests.conftest import auth_user_id, make_user, mark_done

TODAY = date(2026, 8, 12)  # a Wednesday
SETTINGS = AppSettings(reminder_weekday=0)
KEY = "recovery_log"


def _ago(days: int, today: date = TODAY) -> date:
    return today - timedelta(days=days)


# ---- the rule --------------------------------------------------------------


@pytest.mark.parametrize(
    ("last_active", "rest_days", "expected"),
    [
        (None, set(), False),  # a new user has nothing to recover from
        (_ago(0), set(), False),
        (_ago(3), set(), False),  # two missed days
        (_ago(4), set(), True),  # three missed days
        (_ago(400), set(), True),
        (_ago(4), {_ago(2).isoformat()}, False),  # rest is not a missed day
        (_ago(5), {_ago(2).isoformat()}, True),
    ],
)
def test_needs_recovery_after_three_missed_days(
    last_active: Optional[date], rest_days: set[str], expected: bool
) -> None:
    assert rest.needs_recovery(last_active, TODAY, rest_days) is expected


# ---- the day's quests --------------------------------------------------------


def test_recovery_takes_one_rotating_slot_without_a_twin() -> None:
    for user_id in range(50):
        plain = quests.selected_keys(user_id, TODAY, SETTINGS)
        keys = quests.selected_keys(user_id, TODAY, SETTINGS, recovering=True)
        assert KEY not in plain
        assert keys[:2] == ["mood_checkin", KEY]
        assert len(set(keys)) == 3
        assert "streak_alive" not in keys  # the same task under another name


def test_recovery_fills_the_last_slot_on_a_weigh_in_day() -> None:
    keys = quests.selected_keys(
        1, TODAY, AppSettings(reminder_weekday=TODAY.weekday()), recovering=True
    )
    assert keys == ["mood_checkin", "log_weight", KEY]


def test_recovery_draft_is_small_and_any_log_completes_it() -> None:
    draft = quests.draft_for_key(KEY, TODAY)
    assert (draft.domain, draft.xp_value) == ("recovery", 20)
    # The quest row shows only the title, so the title must say what to do.
    assert draft.title == "Welcome back: log anything"
    nothing = QuestDetectionFacts(date=TODAY.isoformat())
    logged = QuestDetectionFacts(date=TODAY.isoformat(), has_any_entry=True)
    assert quests.reconcile([draft], nothing)[0].status == "open"
    assert quests.reconcile([draft], logged)[0].status == "done"


def test_replacement_never_offers_the_recovery_quest_or_its_twin() -> None:
    for user_id in range(50):
        _, key = quests.can_replace(user_id, TODAY, {"mood_checkin", KEY}, 0)
        assert key not in (None, KEY, "streak_alive")
        _, key = quests.can_replace(user_id, TODAY, {"mood_checkin"}, 0)
        assert key != KEY


# ---- API -----------------------------------------------------------------------


async def _today_quests(client) -> dict[str, dict]:
    rows = (await client.get("/api/quests")).json()["quests"]
    assert len(rows) == 3
    return {row["key"]: row for row in rows}


@pytest.mark.asyncio
async def test_lapsed_user_gets_the_quest_and_a_log_completes_it(
    auth_client, app
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    db.insert_meal(user_id, _ago(4, date.today()).isoformat(), 500.0)
    assert (await _today_quests(auth_client))[KEY]["status"] == "open"
    db.insert_meal(user_id, date.today().isoformat(), 500.0)
    assert (await _today_quests(auth_client))[KEY]["status"] == "done"


@pytest.mark.asyncio
async def test_a_log_made_before_the_first_read_still_earns_it(
    auth_client, app
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    for days in (4, 0):
        db.insert_meal(user_id, _ago(days, date.today()).isoformat(), 500.0)
    assert (await _today_quests(auth_client))[KEY]["status"] == "done"


@pytest.mark.asyncio
async def test_a_new_user_does_not_get_it_from_another_users_logs(auth_client, app) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    assert KEY not in await _today_quests(auth_client)
    other = make_user(db, "other-user")
    db.insert_meal(other.id, _ago(9, date.today()).isoformat(), 500.0)
    assert db.last_active_date(user_id, date.today()) is None


@pytest.mark.asyncio
async def test_a_planned_rest_day_delays_it(auth_client, app) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    db.insert_meal(user_id, _ago(4, date.today()).isoformat(), 500.0)
    db.add_rest_day(user_id, _ago(1, date.today()))
    assert KEY not in await _today_quests(auth_client)


@pytest.mark.asyncio
async def test_last_active_date_reads_every_log_and_done_quests(
    auth_client, app
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    today = date.today()

    def last() -> Optional[date]:
        return db.last_active_date(user_id, today)

    db.insert_quests(
        user_id,
        _ago(1, today).isoformat(),
        [quests.draft_for_key("log_meal", _ago(1, today))],
    )
    assert last() is None  # an open quest is not activity
    db.insert_meal(user_id, _ago(9, today).isoformat(), 500.0)
    assert last() == _ago(9, today)
    mark_done(db, user_id, _ago(5, today), ["log_meal"])
    assert last() == _ago(5, today)
    db.insert_meal(user_id, today.isoformat(), 500.0)
    assert last() == _ago(5, today)  # today does not count
