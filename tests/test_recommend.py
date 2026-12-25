"""Rules-based quest scoring (R3 slice 1): recommend.py is pure, so these
tests feed it settings and past quest rows directly. The route and database
wiring is covered at the end through the API."""

from datetime import date, timedelta

import pytest

import quests
import recommend
from constants import DOMAIN_QUESTS, GOAL_QUESTS, PRIMARY_GOALS, QUEST_LEVELS, QUEST_POOL
from database import Database
from models import AppSettings, Quest
from tests.conftest import auth_user_id, make_user

TODAY = date(2026, 8, 12)  # a Wednesday: not a weigh-in day for Monday users
SETTINGS = AppSettings(reminder_weekday=0)
ROTATING = {"exercise_10", "log_meal", "streak_alive", "habit_checkin", "walk_5000"}


def _past(key: str, days_ago: int, status: str, level: str = "normal") -> Quest:
    entry = next(e for e in QUEST_POOL if e[0] == key)
    day = TODAY - timedelta(days=days_ago)
    return Quest(
        id=days_ago,
        date=day.isoformat(),
        quest_key=key,
        domain=entry[1],
        title=entry[2],
        description=entry[3],
        xp_value=entry[4],
        status=status,
        difficulty=level if key in QUEST_LEVELS else entry[5],
        source="rules",
        created_at="",
    )


def _share(key: str, settings: AppSettings, history: list[Quest]) -> float:
    """How often ``key`` is assigned on TODAY over many users."""
    weights = recommend.rotation_weights(TODAY, settings, history)
    users = range(1, 1001)
    hits = sum(
        key in quests.selected_keys(user_id, TODAY, settings, weights)
        for user_id in users
    )
    return hits / len(users)


def test_no_goals_and_no_history_gives_equal_weights_and_the_plain_rotation() -> None:
    weights = recommend.rotation_weights(TODAY, SETTINGS, [])
    assert weights == {key: 1.0 for key in ROTATING}
    for user_id in range(1, 200):
        assert quests.selected_keys(
            user_id, TODAY, SETTINGS, weights
        ) == quests.selected_keys(user_id, TODAY, SETTINGS)


def test_goals_and_domains_raise_the_matching_quests() -> None:
    fitness = AppSettings(primary_goal="fitness", health_domains=["exercise"])
    weights = recommend.rotation_weights(TODAY, fitness, [])
    assert weights["exercise_10"] == 2.0
    assert weights["log_meal"] == 1.0

    nutrition = AppSettings(health_domains=["nutrition"])
    assert recommend.rotation_weights(TODAY, nutrition, [])["log_meal"] == 1.5

    # A secondary goal counts like the primary goal, but only once.
    secondary = AppSettings(primary_goal="fitness", secondary_goals=["weight_loss"])
    weights = recommend.rotation_weights(TODAY, secondary, [])
    assert weights["exercise_10"] == 1.5
    assert weights["log_meal"] == 1.5


def test_unknown_goal_or_domain_is_neutral() -> None:
    odd = AppSettings(primary_goal="juggling", health_domains=["astrology"])
    assert set(recommend.rotation_weights(TODAY, odd, []).values()) == {1.0}


@pytest.mark.parametrize("status", ["skipped", "replaced"])
def test_three_rejections_lower_the_weight(status: str) -> None:
    two = [_past("log_meal", d, status) for d in (3, 5)]
    assert recommend.rotation_weights(TODAY, SETTINGS, two)["log_meal"] == 1.0
    three = two + [_past("log_meal", 7, status)]
    weights = recommend.rotation_weights(TODAY, SETTINGS, three)
    assert weights["log_meal"] == 0.5
    assert weights["habit_checkin"] == 1.0


def test_three_misses_at_the_easiest_level_lower_the_weight() -> None:
    missed = [_past("exercise_10", d, "open", "easy") for d in (2, 4, 6)]
    assert recommend.rotation_weights(TODAY, SETTINGS, missed)["exercise_10"] == 0.5
    # A completion inside the run ends it.
    recovered = [_past("exercise_10", 2, "done", "easy"), *missed[1:]]
    assert recommend.rotation_weights(TODAY, SETTINGS, recovered)["exercise_10"] == 1.0
    # At a harder level the misses lower the level, so the weight stays.
    normal = [_past("exercise_10", d, "open") for d in (2, 4, 6)]
    assert recommend.rotation_weights(TODAY, SETTINGS, normal)["exercise_10"] == 1.0
    # Quests without levels have no easier level to move to.
    small = [_past("log_meal", d, "open") for d in (2, 4, 6)]
    assert recommend.rotation_weights(TODAY, SETTINGS, small)["log_meal"] == 1.0


def test_under_forty_percent_of_the_last_seven_lowers_the_harder_quest() -> None:
    def rows(statuses: str) -> list[Quest]:
        return [
            _past("exercise_10", 2 + i, "done" if s == "d" else "open")
            for i, s in enumerate(statuses)
        ]

    # Newest first; no run of three misses at the newest end.
    two_of_seven = rows("oodoodo")
    assert recommend.rotation_weights(TODAY, SETTINGS, two_of_seven)["exercise_10"] == 0.5
    three_of_seven = rows("oodoodd")
    assert recommend.rotation_weights(TODAY, SETTINGS, three_of_seven)["exercise_10"] == 1.0
    six_attempts = rows("oodooo")
    assert recommend.rotation_weights(TODAY, SETTINGS, six_attempts)["exercise_10"] == 1.0


def _level(*rows: tuple[str, str]) -> str:
    """The next exercise level after (status, level) rows, newest first."""
    history = [
        _past("exercise_10", 2 + i, status, level)
        for i, (status, level) in enumerate(rows)
    ]
    level = recommend.quest_levels(history)["exercise_10"]
    assert recommend.quest_levels(history[::-1])["exercise_10"] == level
    return level


def test_misses_and_completions_move_the_level_one_step() -> None:
    assert _level() == "normal"
    assert _level(*[("open", "normal")] * 2) == "normal"
    assert _level(*[("open", "normal")] * 3) == "easy"
    assert _level(*[("open", "challenge")] * 3) == "normal"
    assert _level(*[("open", "easy")] * 3) == "easy"
    assert _level(*[("done", "normal")] * 4) == "normal"
    assert _level(*[("done", "normal")] * 5) == "challenge"
    assert _level(*[("done", "easy")] * 5) == "normal"
    assert _level(*[("done", "challenge")] * 5) == "challenge"


def test_a_run_counts_attempts_at_the_current_level_only() -> None:
    # The step to easy starts a new run; older misses do not count again.
    assert _level(("done", "easy"), *[("open", "normal")] * 3) == "easy"
    # The user picked challenge yesterday: it carries over.
    assert _level(("open", "challenge"), *[("open", "normal")] * 2) == "challenge"
    # A mixed run changes nothing, and rejected rows are not attempts.
    assert _level(("open", "normal"), ("done", "normal"), *[("open", "normal")] * 2) == "normal"
    assert _level(*[("skipped", "normal")] * 5) == "normal"
    assert _level(("open", "normal"), ("replaced", "normal"), *[("open", "normal")] * 2) == "easy"


def test_history_order_does_not_change_the_result() -> None:
    history = [
        _past("exercise_10", 2, "done"),
        *[_past("exercise_10", d, "open") for d in (4, 6, 8)],
    ]
    forward = recommend.rotation_weights(TODAY, SETTINGS, history)
    assert forward == recommend.rotation_weights(TODAY, SETTINGS, history[::-1])
    assert forward["exercise_10"] == 1.0


def test_a_quest_from_yesterday_is_less_likely_today() -> None:
    yesterday = [_past("habit_checkin", 1, "done")]
    assert recommend.rotation_weights(TODAY, SETTINGS, yesterday)["habit_checkin"] == 0.7
    older = [_past("habit_checkin", 2, "done")]
    assert recommend.rotation_weights(TODAY, SETTINGS, older)["habit_checkin"] == 1.0


def test_weights_move_the_programme_but_never_remove_a_quest() -> None:
    """Strategy R3 exit condition: different goals and history give
    meaningfully different programmes."""
    fitness = AppSettings(primary_goal="fitness", health_domains=["exercise"])
    rejected = [_past("exercise_10", d, "skipped") for d in (2, 4, 6)]
    missed = [_past("exercise_10", d, "open") for d in (3, 5, 7)]
    keen = _share("exercise_10", fitness, [])
    plain = _share("exercise_10", SETTINGS, [])
    unwilling = _share("exercise_10", SETTINGS, rejected + missed)
    assert keen > plain + 0.1
    assert plain > unwilling + 0.1
    assert unwilling > 0.05


def test_replacement_uses_the_same_weights() -> None:
    weights = {key: 1.0 for key in ROTATING}
    weights["log_meal"] = 1e-9
    assigned = {"mood_checkin", "exercise_10", "streak_alive"}
    for user_id in range(1, 50):
        assert quests.can_replace(user_id, TODAY, assigned, 0, weights) == (
            True,
            "habit_checkin",
        )


def test_goal_and_domain_maps_use_known_values() -> None:
    assert set(GOAL_QUESTS) <= set(PRIMARY_GOALS)
    for keys in (*GOAL_QUESTS.values(), *DOMAIN_QUESTS.values()):
        assert set(keys) <= ROTATING


def test_list_quests_between_is_scoped_and_bounded(tmp_path) -> None:
    db = Database(str(tmp_path / "recommend.db"))
    db.init_schema()
    try:
        alice = make_user(db, "alice")
        bob = make_user(db, "bob")
        for day in (date(2026, 8, 1), date(2026, 8, 2), date(2026, 8, 3)):
            db.insert_quests(
                alice.id, day.isoformat(), [quests.draft_for_key("log_meal", day)]
            )
        db.insert_quests(
            bob.id,
            "2026-08-02",
            [quests.draft_for_key("exercise_10", date(2026, 8, 2))],
        )
        rows = db.list_quests_between(alice.id, "2026-08-01", "2026-08-03")
        assert [(q.date, q.quest_key) for q in rows] == [
            ("2026-08-02", "log_meal"),
            ("2026-08-01", "log_meal"),
        ]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_api_uses_goals_and_history_for_assign_and_replace(
    auth_client, app, monkeypatch
) -> None:
    """The routes score with the stored goals and the past rows only, and both
    the assignment and the replacement follow the weights. The stub weights
    fix the order, so the result does not depend on today's date."""
    db = app.state.db
    user_id = auth_user_id(app)
    today = date.today()
    # Not a weigh-in day, so two rotating quests are assigned.
    db.update_settings(
        user_id,
        {"primary_goal": "fitness", "reminder_weekday": (today.weekday() + 1) % 7},
    )
    for days_ago in (2, 27, 40):  # the last one is outside the window
        day = today - timedelta(days=days_ago)
        db.insert_quests(
            user_id, day.isoformat(), [quests.draft_for_key("log_meal", day)]
        )
    calls: list[tuple[date, str | None, list[str]]] = []

    def weights(
        day: date, settings: AppSettings, history: list[Quest]
    ) -> dict[str, float]:
        calls.append((day, settings.primary_goal, [q.date for q in history]))
        return {
            "habit_checkin": 1e12,
            "streak_alive": 1e8,
            "log_meal": 1.0,
            "exercise_10": 1e-8,
        }

    monkeypatch.setattr(recommend, "rotation_weights", weights)

    def keys() -> list[str]:
        rows = db.list_quests_for_date(user_id, today.isoformat())
        return [q.quest_key for q in rows]

    first = (await auth_client.get("/api/quests")).json()["quests"]
    assert keys() == ["mood_checkin", "habit_checkin", "streak_alive"]
    second = (await auth_client.get("/api/quests")).json()["quests"]
    assert [q["id"] for q in second] == [q["id"] for q in first]

    response = await auth_client.post(f"/api/quests/{first[-1]['id']}/replace")
    assert response.status_code == 200
    assert keys()[-1] == "log_meal"

    window = [(today - timedelta(days=n)).isoformat() for n in (2, 27)]
    # Scored once for the assignment and once for the replacement.
    assert calls == [(today, "fitness", window)] * 2
