"""Light day and quiet day (R6): the rules, the swaps and the API."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any, Optional

import pytest

import quests
import recommend
import rest
from day_limit import day_limit
from models import AppSettings, Quest
from quest_catalogue import SPECS
from scheduler import run_due_checks
from tests.conftest import auth_user_id, make_user

TODAY = date(2026, 8, 12)  # a Wednesday
HARD = {"walk_5000", "cardio_20", "gym_20"}
UNQUIET = {"log_weight", "log_meal", "recovery_log", "streak_alive"}


def _rows(*statuses: str, key: str = "log_meal") -> list[Quest]:
    """One past quest per day, newest first."""
    return [
        replace(
            quests.draft_for_key(key, TODAY - timedelta(days=n)), id=n, status=status
        )
        for n, status in enumerate(statuses, start=1)
    ]


# ---- the limit -------------------------------------------------------------


@pytest.mark.parametrize(
    ("sleep", "exercise", "returning", "effort"),
    [
        (None, 0, False, 2),  # no sleep data: the rule does not apply
        (59, 0, False, 2),  # the watch recorded only a part of the night
        (179, 0, False, 2),
        (180, 0, False, 1),
        (359, 0, False, 1),
        (360, 0, False, 2),
        (None, 44, False, 2),
        (None, 45, False, 1),
        (None, 0, True, 1),
    ],
)
def test_limit_rules(
    sleep: Optional[int], exercise: int, returning: bool, effort: int
) -> None:
    limit = day_limit(sleep, exercise, returning, [])
    assert limit.effort == effort
    assert (limit.reason is None) is (effort == 2)


def test_limit_needs_ten_quests_and_ignores_choices() -> None:
    few = ["done"] * 3 + ["open"] * 7
    assert day_limit(None, 0, False, _rows(*few)).effort == 1
    assert day_limit(None, 0, False, _rows(*few[:9])).effort == 2
    assert day_limit(None, 0, False, _rows("done", *few[:9])).effort == 2
    # Skipped and replaced quests leave only seven attempts here.
    chosen = ["skipped", "replaced", "skipped"] + ["open"] * 7
    assert day_limit(None, 0, False, _rows(*chosen)).effort == 2
    # Only the newest ten count.
    assert day_limit(None, 0, False, _rows(*["done"] * 4, *["open"] * 20)).effort == 2


def test_the_reason_names_the_first_rule() -> None:
    assert day_limit(320, 50, True, []).reason == "You slept 5 h 20 min, so today is light."
    assert day_limit(None, 60, True, []).reason == "You moved for 1 h yesterday, so today is light."


def test_three_light_days_after_a_gap() -> None:
    def returning(*active_days_ago: int, off: tuple[int, ...] = ()) -> bool:
        active = {TODAY - timedelta(days=n) for n in active_days_ago}
        before = [
            max((d for d in active if d < TODAY - timedelta(days=back)), default=None)
            for back in range(3)
        ]
        days_off = {(TODAY - timedelta(days=n)).isoformat() for n in off}
        return rest.is_returning(before, TODAY, days_off)

    assert returning(4)  # day 1: nothing for three days
    assert returning(1, 5)  # day 2
    assert returning(1, 2, 6)  # day 3
    assert not returning(1, 2, 3, 7)  # day 4
    assert not returning(3)  # two missed days are no gap
    assert not returning(4, off=(2,))
    assert not returning()  # a new user


# ---- the keys --------------------------------------------------------------


def test_a_light_day_gives_no_hard_quest_or_hardest_level() -> None:
    assert quests.keys_to_avoid(2, {}, quiet=False) == set()
    assert quests.keys_to_avoid(1, {}, quiet=False) == HARD
    hardest = quests.keys_to_avoid(1, {"exercise_10": "challenge"}, quiet=False)
    assert hardest == HARD | {"exercise_10"}
    settings = AppSettings(reminder_weekday=0)
    for user_id in range(200):
        keys = quests.selected_keys(
            user_id, TODAY, settings, tracks_steps=True, avoid=hardest
        )
        assert len(keys) == 3 and not hardest & set(keys)
        _, key = quests.can_replace(user_id, TODAY, set(keys), 0, avoid=hardest)
        assert key is not None and key not in hardest


def test_quiet_quests_need_no_movement_food_or_weight() -> None:
    quiet = {key for key, spec in SPECS.items() if spec.quiet}
    assert len(quiet) >= 10 and "mood_checkin" in quiet
    for key in quiet:
        assert not SPECS[key].moves and SPECS[key].domain != "nutrition"
    assert not quiet & UNQUIET


def test_a_swap_by_the_app_is_no_rejection() -> None:
    rows = _rows("replaced", "replaced", "replaced")
    old = [replace(q, date="2026-07-20", source="quiet") for q in rows]
    weights = recommend.rotation_weights(TODAY, AppSettings(), old)
    assert weights["log_meal"] == 1.0
    mine = [replace(q, source="manual") for q in old]
    assert recommend.rotation_weights(TODAY, AppSettings(), mine)["log_meal"] == 0.5


# ---- API -------------------------------------------------------------------


def _iso(days_ago: int = 0) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _seed(app: Any, *keys: str) -> int:
    user_id = auth_user_id(app)
    drafts = [quests.draft_for_key(key, date.today()) for key in keys]
    app.state.db.insert_quests(user_id, _iso(), drafts)
    return user_id


def _sleep(app: Any, user_id: int, minutes: int) -> None:
    with app.state.db._tx() as conn:
        conn.execute(
            "INSERT INTO health_samples (user_id, kind, start_s, end_s, date, value)"
            " VALUES (?, 'sleep', 0, 1, ?, ?)",
            (user_id, _iso(), minutes),
        )


def _by_key(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {quest["key"]: quest for quest in data["quests"]}


@pytest.mark.asyncio
async def test_late_sleep_data_changes_nothing_before_the_tap(auth_client, app) -> None:
    user_id = _seed(app, "mood_checkin", "gym_20", "good_thing")
    before = (await auth_client.get("/api/quests")).json()
    assert before["day"] == {"quiet": False, "reason": None, "too_hard": False}
    _sleep(app, user_id, 300)
    late = (await auth_client.get("/api/quests")).json()
    assert late["quests"] == before["quests"]
    assert late["day"]["reason"] == "You slept 5 h, so today is light."
    assert late["day"]["too_hard"]

    eased = (await auth_client.post("/api/quests/ease")).json()
    keys = _by_key(eased)
    assert len(keys) == 3 and {"mood_checkin", "good_thing"} < set(keys)
    assert not HARD & set(keys) and not eased["day"]["too_hard"]
    assert eased["can_replace"]  # the one replacement of the day is still there
    assert (await auth_client.post("/api/quests/ease")).json() == eased


@pytest.mark.asyncio
async def test_a_level_that_the_user_chose_stays(auth_client, app) -> None:
    user_id = _seed(app, "mood_checkin", "exercise_10", "good_thing")
    _sleep(app, user_id, 300)
    quest = _by_key((await auth_client.get("/api/quests")).json())["exercise_10"]
    await auth_client.post(f"/api/quests/{quest['id']}/level", json={"level": "challenge"})
    data = (await auth_client.post("/api/quests/ease")).json()
    assert _by_key(data)["exercise_10"]["difficulty"] == "challenge"
    assert not data["day"]["too_hard"]


@pytest.mark.asyncio
async def test_exercise_yesterday_makes_the_new_quests_light(auth_client, app) -> None:
    db = app.state.db
    db.insert_exercise(auth_user_id(app), _iso(1), "run", 50)
    data = (await auth_client.get("/api/quests")).json()
    assert "50 min yesterday" in data["day"]["reason"]
    assert not data["day"]["too_hard"] and not HARD & set(_by_key(data))


@pytest.mark.asyncio
async def test_quiet_day_swaps_and_comes_back(auth_client, app) -> None:
    user_id = _seed(app, "log_weight", "exercise_10", "good_thing")
    db = app.state.db
    first = (await auth_client.get("/api/quests")).json()
    quiet = (await auth_client.post("/api/quiet-day")).json()
    keys = _by_key(quiet)
    assert quiet["day"] == {"quiet": True, "reason": None, "too_hard": False}
    assert len(keys) == 3 and "good_thing" in keys
    assert all(SPECS[key].quiet for key in keys)
    assert quiet["can_replace"]
    assert (await auth_client.post("/api/quiet-day")).json() == quiet

    # A finished quiet quest stays, so only one quest comes back.
    done = next(q for key, q in keys.items() if key != "good_thing")
    await auth_client.post(f"/api/quests/{done['id']}/complete")
    after = (await auth_client.delete("/api/quiet-day")).json()
    assert set(_by_key(after)) == {"log_weight", "good_thing", done["key"]}
    assert not after["day"]["quiet"]
    assert len(first["quests"]) == len(after["quests"])
    assert db.list_days_off(user_id) == set()
    assert (await auth_client.delete("/api/quiet-day")).status_code == 404


@pytest.mark.asyncio
async def test_quiet_day_keeps_finished_quests_and_replaces_quietly(
    auth_client, app
) -> None:
    user_id = _seed(app, "mood_checkin", "log_meal", "exercise_10")
    app.state.db.insert_meal(user_id, _iso(), 500.0)
    keys = _by_key((await auth_client.post("/api/quiet-day")).json())
    assert keys["log_meal"]["status"] == "done" and "exercise_10" not in keys
    new = next(q for key, q in keys.items() if key not in ("mood_checkin", "log_meal"))
    fresh = (await auth_client.post(f"/api/quests/{new['id']}/replace")).json()
    assert SPECS[fresh["key"]].quiet
    assert not (await auth_client.get("/api/quests")).json()["can_replace"]


@pytest.mark.asyncio
async def test_quiet_days_are_not_missed_and_use_no_rest_day(auth_client, app) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    db.insert_meal(user_id, _iso(4), 500.0)
    db.insert_meal(user_id, _iso(), 500.0)
    for days_ago in (1, 2, 3):
        db.start_quiet_day(user_id, date.today() - timedelta(days=days_ago), [])
    assert (await auth_client.get("/api/streaks")).json()["meal_days"] == 2
    assert (await auth_client.get("/api/records")).json()["current_streak"] == 2
    data = (await auth_client.get("/api/quests")).json()
    assert "recovery_log" not in _by_key(data) and data["day"]["reason"] is None
    assert (await auth_client.get("/api/rest-days")).json() == {"today": False, "days": []}
    assert db.add_rest_day(user_id, date.today())


@pytest.mark.asyncio
async def test_quiet_day_sends_no_exercise_or_weigh_in_message(
    auth_client, app, stub_push
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    db.add_subscription(user_id, "https://push.example.com/quiet", "p256dh", "auth")
    today = date.today()
    db.update_settings(user_id, {"reminder_weekday": today.weekday()})
    await auth_client.post("/api/quiet-day")
    late = datetime.combine(today, datetime.max.time())
    assert await run_due_checks(app.state, late) == 1  # only the tip
    assert db.is_notification_sent(user_id, today.isoformat(), "exercise")


@pytest.mark.asyncio
async def test_quiet_day_is_private_and_needs_a_user(auth_client, app) -> None:
    db = app.state.db
    other = make_user(db, "other-user")
    db.start_quiet_day(other.id, date.today(), [])
    assert not (await auth_client.get("/api/quests")).json()["day"]["quiet"]
    assert (await auth_client.delete("/api/quiet-day")).status_code == 404
    assert db.is_quiet_day(other.id, date.today())
    auth_client.cookies.clear()
    for method, url in (
        ("POST", "/api/quiet-day"),
        ("DELETE", "/api/quiet-day"),
        ("POST", "/api/quests/ease"),
    ):
        assert (await auth_client.request(method, url)).status_code == 401
