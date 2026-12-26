"""Quest levels through the API: the level comes from the history, the user can
change it while the quest is open, and the XP follows the level."""

from datetime import date, timedelta
from typing import get_args

import pytest

import quests
import recommend
from quest_catalogue import QUEST_LEVELS, SPECS
from routes import QuestLevelIn
from tests.conftest import auth_user_id

HEAVY = {**dict.fromkeys(SPECS, 1.0), "exercise_10": 1e12}


@pytest.fixture
def exercise_day(monkeypatch) -> None:
    """Make the rotation always assign the exercise quest."""
    monkeypatch.setattr(recommend, "rotation_weights", lambda *_: HEAVY)


def _miss(db, user_id: int, days: tuple[int, ...]) -> None:
    for days_ago in days:
        day = date.today() - timedelta(days=days_ago)
        db.insert_quests(
            user_id, day.isoformat(), [quests.draft_for_key("exercise_10", day)]
        )


async def _exercise(client) -> dict:
    rows = (await client.get("/api/quests")).json()["quests"]
    return next(q for q in rows if q["key"] == "exercise_10")


def test_payload_levels_match_the_catalogue() -> None:
    accepted = get_args(QuestLevelIn.model_fields["level"].annotation)
    for options in QUEST_LEVELS.values():
        assert tuple(level for level, _, _ in options) == accepted


@pytest.mark.asyncio
async def test_misses_assign_the_easy_level(auth_client, app, exercise_day) -> None:
    _miss(app.state.db, auth_user_id(app), (2, 4, 6))
    quest = await _exercise(auth_client)
    assert (quest["title"], quest["xp_value"], quest["difficulty"]) == (
        "Move for 5 minutes",
        20,
        "easy",
    )


@pytest.mark.asyncio
async def test_replacement_gets_the_level_too(auth_client, app, monkeypatch) -> None:
    # Two quests without movement, so the exercise quest stays possible.
    light = {**HEAVY, "exercise_10": 1e-12, "log_meal": 1e12, "habit_checkin": 1e12}
    monkeypatch.setattr(recommend, "rotation_weights", lambda *_: light)
    _miss(app.state.db, auth_user_id(app), (2, 4, 6))
    rows = (await auth_client.get("/api/quests")).json()["quests"]
    assert "exercise_10" not in {q["key"] for q in rows}
    monkeypatch.setattr(recommend, "rotation_weights", lambda *_: HEAVY)
    fresh = (await auth_client.post(f"/api/quests/{rows[0]['id']}/replace")).json()
    assert (fresh["key"], fresh["difficulty"]) == ("exercise_10", "easy")


@pytest.mark.asyncio
async def test_user_changes_the_level_and_earns_its_xp(auth_client, exercise_day) -> None:
    body = (await auth_client.get("/api/quests")).json()
    assert body["levels"]["exercise_10"] == [
        {"level": "easy", "minutes": 5, "xp_value": 20},
        {"level": "normal", "minutes": 10, "xp_value": 40},
        {"level": "challenge", "minutes": 20, "xp_value": 60},
    ]
    quest = await _exercise(auth_client)
    assert quest["difficulty"] == "normal"
    url = f"/api/quests/{quest['id']}"
    changed = await auth_client.post(f"{url}/level", json={"level": "challenge"})
    assert changed.status_code == 200
    assert changed.json()["title"] == "Move for 20 minutes"

    today = date.today().isoformat()
    log = {"date": today, "exercise_type": "walk", "duration_min": 12}
    assert (await auth_client.post("/api/exercise", json=log)).status_code == 201
    assert (await _exercise(auth_client))["status"] == "open"  # 12 of 20 minutes
    assert (await auth_client.post("/api/exercise", json=log)).status_code == 201
    done = await _exercise(auth_client)
    assert (done["status"], done["xp_value"]) == ("done", 60)

    # A finished quest keeps its level and XP.
    late = await auth_client.post(f"{url}/level", json={"level": "easy"})
    assert late.status_code == 409
    assert (await _exercise(auth_client))["xp_value"] == 60


@pytest.mark.asyncio
async def test_easier_level_completes_from_minutes_already_logged(
    auth_client, exercise_day
) -> None:
    today = date.today().isoformat()
    log = {"date": today, "exercise_type": "walk", "duration_min": 6}
    assert (await auth_client.post("/api/exercise", json=log)).status_code == 201
    quest = await _exercise(auth_client)
    assert quest["status"] == "open"
    await auth_client.post(f"/api/quests/{quest['id']}/level", json={"level": "easy"})
    done = await _exercise(auth_client)
    assert (done["status"], done["xp_value"]) == ("done", 20)


@pytest.mark.asyncio
async def test_level_change_is_validated_and_owned(
    auth_client, app, exercise_day
) -> None:
    db = app.state.db
    rows = (await auth_client.get("/api/quests")).json()["quests"]
    quest = await _exercise(auth_client)
    url = f"/api/quests/{quest['id']}/level"
    assert (await auth_client.post(url, json={"level": "extreme"})).status_code == 422
    mood = next(q for q in rows if q["key"] == "mood_checkin")
    fixed = await auth_client.post(
        f"/api/quests/{mood['id']}/level", json={"level": "easy"}
    )
    assert fixed.status_code == 409

    stranger = auth_user_id(app) + 1
    draft = quests.draft_for_key("exercise_10", date.today(), "easy")
    assert db.set_quest_level(stranger, quest["id"], draft) is None
    missing = await auth_client.post(
        "/api/quests/999999/level", json={"level": "easy"}
    )
    assert missing.status_code == 404
    assert (await _exercise(auth_client))["difficulty"] == "normal"

    auth_client.cookies.clear()
    assert (await auth_client.post(url, json={"level": "easy"})).status_code == 401
