"""Planned rest days (R3): the limit, the momentum and streak rules, and the
API."""

from datetime import date, timedelta

import pytest

import momentum
import quests
import recommend
import rest
import streaks
from models import MealEntry, MomentumDayFacts
from tests.conftest import auth_user_id, make_user

TODAY = date(2026, 8, 12)


def _day(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def _good(days_ago: int) -> MomentumDayFacts:
    return MomentumDayFacts(
        date=_day(days_ago), assigned_quests=3, done_quests=1, log_rows=1
    )


def _meal(days_ago: int) -> MealEntry:
    return MealEntry(
        id=days_ago, date=_day(days_ago), time=None, calories=500.0, created_at=""
    )


# ---- pure rules ----------------------------------------------------------


def test_can_plan_accepts_today_and_the_next_ninety_days() -> None:
    assert not rest.can_plan(TODAY - timedelta(days=1), TODAY)
    assert rest.can_plan(TODAY, TODAY)
    assert rest.can_plan(TODAY + timedelta(days=90), TODAY)
    assert not rest.can_plan(TODAY + timedelta(days=91), TODAY)


def test_limit_is_two_in_any_seven_days() -> None:
    def fits(*offsets: int) -> bool:
        """Whether TODAY fits next to rest days at these day offsets."""
        return rest.within_limit(TODAY, {_day(-offset) for offset in offsets})

    assert fits()
    assert fits(1)
    assert not fits(1, 2)
    assert not fits(-1, -2)
    assert not fits(-3, 3)  # the span -3..3 is seven days
    assert fits(-4, 3)  # the span -4..3 is eight days
    assert fits(-6, 1) and not fits(-5, 1)
    assert fits(0, 1)  # marking a day again adds nothing


# ---- momentum --------------------------------------------------------------


def test_a_rest_day_does_not_lower_momentum() -> None:
    facts = [_good(n) for n in range(30) if n != 4]
    assert momentum.momentum_state(facts, TODAY).successful_days == 20
    rested = momentum.momentum_state(facts, TODAY, {_day(4)})
    assert (rested.successful_days, rested.window_days) == (21, 21)
    assert momentum.window_start(TODAY, {_day(4)}) == TODAY - timedelta(days=21)
    assert momentum.window_start(TODAY, set()) == TODAY - timedelta(days=20)


def test_a_rest_day_adds_no_success_by_itself() -> None:
    state = momentum.momentum_state([], TODAY, {_day(0), _day(3)})
    assert state.successful_days == 0
    assert (state.today_tier, state.is_successful_today) == ("Rest Day", False)


def test_an_active_rest_day_still_counts() -> None:
    state = momentum.momentum_state([_good(0)], TODAY, {_day(0)})
    assert (state.today_tier, state.successful_days) == ("Good Day", 1)


# ---- meal streak -----------------------------------------------------------


def test_rest_days_bridge_the_meal_streak_without_adding_to_it() -> None:
    meals = [_meal(n) for n in (0, 1, 4, 5)]
    assert streaks.meal_streak(meals, TODAY) == 2
    assert streaks.meal_streak(meals, TODAY, {_day(2)}) == 2  # day 3 still breaks
    assert streaks.meal_streak(meals, TODAY, {_day(2), _day(3)}) == 4
    assert streaks.meal_streak(meals, TODAY, {_day(1)}) == 2  # a logged rest day counts
    assert streaks.meal_streak(meals[1:], TODAY, {_day(0), _day(2), _day(3)}) == 3


def test_meal_milestones_follow_the_same_rule() -> None:
    days = [_day(n) for n in (9, 8, 7, 6, 4, 3, 2)]
    assert streaks.first_run_milestones(days, (7,)) == {}
    assert streaks.first_run_milestones(days, (7,), {_day(5)}) == {7: _day(2)}


# ---- API -------------------------------------------------------------------


def _iso(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


@pytest.mark.asyncio
async def test_rest_day_lifecycle_and_limit(auth_client) -> None:
    url = "/api/rest-days"
    assert (await auth_client.get(url)).json() == {"today": False, "days": []}
    assert (await auth_client.post(url, json={})).json() == {
        "today": True,
        "days": [_iso(0)],
    }
    planned = await auth_client.post(url, json={"date": _iso(3)})
    assert planned.json() == {"today": True, "days": [_iso(0), _iso(3)]}
    again = await auth_client.post(url, json={"date": _iso(3)})
    assert (again.status_code, again.json()) == (200, planned.json())

    assert (await auth_client.post(url, json={"date": _iso(6)})).status_code == 409
    assert (await auth_client.post(url, json={"date": _iso(7)})).status_code == 200
    for bad in (_iso(-1), _iso(91), "soon"):
        assert (await auth_client.post(url, json={"date": bad})).status_code == 422

    assert (await auth_client.delete(f"{url}/{_iso(0)}")).json() == {
        "today": False,
        "days": [_iso(3), _iso(7)],
    }
    assert (await auth_client.delete(f"{url}/{_iso(0)}")).status_code == 404
    assert (await auth_client.delete(f"{url}/{_iso(-1)}")).status_code == 409


@pytest.mark.asyncio
async def test_rest_day_reaches_momentum_streaks_and_collectibles(
    auth_client, app
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    # Seven logged days with one gap, three days ago.
    for offset in (-7, -6, -5, -4, -2, -1, 0):
        db.insert_meal(user_id, _iso(offset), 500.0)

    async def read() -> tuple[int, bool]:
        streak = (await auth_client.get("/api/streaks")).json()["meal_days"]
        tokens = (await auth_client.get("/api/collectibles")).json()["collectibles"]
        return streak, next(t["earned"] for t in tokens if t["key"] == "meal_7")

    assert await read() == (3, False)
    db.add_rest_day(user_id, date.today() - timedelta(days=3))
    assert await read() == (7, True)

    xp_before = (await auth_client.get("/api/xp")).json()["total_xp"]
    db.add_rest_day(user_id, date.today())
    assert (await auth_client.get("/api/momentum")).json()["today_tier"] == "Rest Day"
    assert (await auth_client.get("/api/xp")).json()["total_xp"] == xp_before


@pytest.mark.asyncio
async def test_an_open_quest_on_a_rest_day_is_not_a_miss(
    auth_client, app, monkeypatch
) -> None:
    db = app.state.db
    user_id = auth_user_id(app)
    for offset in (-2, -4, -6):
        day = date.today() + timedelta(days=offset)
        db.insert_quests(
            user_id, day.isoformat(), [quests.draft_for_key("exercise_10", day)]
        )
    db.add_rest_day(user_id, date.today() - timedelta(days=4))
    seen: list[list[str]] = []

    def levels(history) -> dict[str, str]:
        seen.append([q.date for q in history])
        return {}

    monkeypatch.setattr(recommend, "quest_levels", levels)
    await auth_client.get("/api/quests")
    assert seen == [[_iso(-2), _iso(-6)]]


@pytest.mark.asyncio
async def test_rest_days_are_private_to_each_user(auth_client, app) -> None:
    db = app.state.db
    other = make_user(db, "other-user")
    db.add_rest_day(other.id, date.today())
    assert (await auth_client.get("/api/rest-days")).json()["days"] == []
    assert (await auth_client.delete(f"/api/rest-days/{_iso(0)}")).status_code == 404
    assert db.list_rest_days(other.id) == {_iso(0)}
    auth_client.cookies.clear()
    assert (await auth_client.get("/api/rest-days")).status_code == 401
    assert (await auth_client.post("/api/rest-days", json={})).status_code == 401
    assert (await auth_client.delete(f"/api/rest-days/{_iso(0)}")).status_code == 401
