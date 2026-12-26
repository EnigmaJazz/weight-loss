"""Rules-based quest scoring (R3 slice 1): recommend.py is pure, so these
tests feed it settings and past quest rows directly. The route and database
wiring is covered at the end through the API."""

import re
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

import quests
import recommend
from constants import PRIMARY_GOALS, RECOMMEND_REST_FACTOR, RECOMMEND_STAPLE_WEIGHT
from database import Database
from models import AppSettings, Quest
from quest_catalogue import CATALOGUE, MANDATORY_QUEST_KEYS, QUEST_LEVELS, SPECS
from tests.conftest import auth_user_id, make_user

TODAY = date(2026, 8, 12)  # a Wednesday: not a weigh-in day for Monday users
SETTINGS = AppSettings(reminder_weekday=0)
ROTATING = {key for key in SPECS if key not in MANDATORY_QUEST_KEYS}
BASE = {key: RECOMMEND_STAPLE_WEIGHT if SPECS[key].staple else 1.0 for key in ROTATING}


def _past(key: str, days_ago: int, status: str, level: str = "normal") -> Quest:
    spec = SPECS[key]
    day = TODAY - timedelta(days=days_ago)
    return Quest(
        id=days_ago,
        date=day.isoformat(),
        quest_key=key,
        domain=spec.domain,
        title=spec.title,
        description=spec.description,
        xp_value=spec.xp_value,
        status=status,
        difficulty=level if key in QUEST_LEVELS else spec.size,
        source="rules",
        created_at="",
    )


def _fit(history: list[Quest]) -> float:
    """The weight of exercise_10 without its higher start weight."""
    weights = recommend.rotation_weights(TODAY, SETTINGS, history)
    return weights["exercise_10"] / RECOMMEND_STAPLE_WEIGHT


def _share(key: str, settings: AppSettings, history: list[Quest]) -> float:
    """How often ``key`` is assigned on TODAY over many users."""
    weights = recommend.rotation_weights(TODAY, settings, history)
    users = range(1, 1001)
    hits = sum(
        key in quests.selected_keys(user_id, TODAY, settings, weights)
        for user_id in users
    )
    return hits / len(users)


def test_no_goals_and_no_history_gives_the_start_weights() -> None:
    weights = recommend.rotation_weights(TODAY, SETTINGS, [])
    assert weights == BASE


def test_goals_and_domains_raise_the_matching_quests() -> None:
    fitness = AppSettings(primary_goal="fitness", health_domains=["exercise"])
    weights = recommend.rotation_weights(TODAY, fitness, [])
    assert weights["exercise_10"] == 2.0 * RECOMMEND_STAPLE_WEIGHT
    assert weights["log_meal"] == 1.0

    nutrition = AppSettings(health_domains=["nutrition"])
    assert recommend.rotation_weights(TODAY, nutrition, [])["log_meal"] == 1.5

    # A secondary goal counts like the primary goal, but only once.
    secondary = AppSettings(primary_goal="fitness", secondary_goals=["weight_loss"])
    weights = recommend.rotation_weights(TODAY, secondary, [])
    assert weights["exercise_10"] == 1.5 * RECOMMEND_STAPLE_WEIGHT
    assert weights["log_meal"] == 1.5


def test_unknown_goal_or_domain_is_neutral() -> None:
    odd = AppSettings(primary_goal="juggling", health_domains=["astrology"])
    assert set(recommend.rotation_weights(TODAY, odd, []).values()) == set(BASE.values())


@pytest.mark.parametrize("status", ["skipped", "replaced"])
def test_three_rejections_lower_the_weight(status: str) -> None:
    two = [_past("log_meal", d, status) for d in (9, 11)]
    assert recommend.rotation_weights(TODAY, SETTINGS, two)["log_meal"] == 1.0
    three = two + [_past("log_meal", 13, status)]
    weights = recommend.rotation_weights(TODAY, SETTINGS, three)
    assert weights["log_meal"] == 0.5
    assert weights["habit_checkin"] == 1.0


def test_three_misses_at_the_easiest_level_lower_the_weight() -> None:
    missed = [_past("exercise_10", d, "open", "easy") for d in (2, 4, 6)]
    assert _fit(missed) == 0.5
    # A completion inside the run ends it.
    recovered = [_past("exercise_10", 2, "done", "easy"), *missed[1:]]
    assert _fit(recovered) == 1.0
    # At a harder level the misses lower the level, so the weight stays.
    normal = [_past("exercise_10", d, "open") for d in (2, 4, 6)]
    assert _fit(normal) == 1.0
    # Quests without levels have no easier level to move to.
    small = [_past("log_meal", d, "open") for d in (9, 11, 13)]
    assert recommend.rotation_weights(TODAY, SETTINGS, small)["log_meal"] == 1.0


def test_under_forty_percent_of_the_last_seven_lowers_the_harder_quest() -> None:
    def rows(statuses: str) -> list[Quest]:
        return [
            _past("exercise_10", 2 + i, "done" if s == "d" else "open")
            for i, s in enumerate(statuses)
        ]

    # Newest first; no run of three misses at the newest end.
    two_of_seven = rows("oodoodo")
    assert _fit(two_of_seven) == 0.5
    three_of_seven = rows("oodoodd")
    assert _fit(three_of_seven) == 1.0
    six_attempts = rows("oodooo")
    assert _fit(six_attempts) == 1.0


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
    assert _fit(history) == 1.0


def test_a_quest_waits_a_week_and_a_staple_does_not() -> None:
    def weight(key: str, days_ago: int, status: str = "done") -> float:
        history = [_past(key, days_ago, status)]
        return recommend.rotation_weights(TODAY, SETTINGS, history)[key]

    for status in ("done", "open", "replaced"):
        assert weight("breathe_3", 7, status) == RECOMMEND_REST_FACTOR
        assert weight("breathe_3", 8, status) == 1.0
    assert weight("exercise_10", 1) == 0.7 * RECOMMEND_STAPLE_WEIGHT
    assert weight("exercise_10", 2) == RECOMMEND_STAPLE_WEIGHT


@pytest.mark.parametrize("tracks_steps", [False, True])
def test_twelve_weeks_are_varied_and_the_level_still_goes_up(tracks_steps) -> None:
    """A user who finishes everything: quests do not come back within a week,
    and exercise_10 comes often enough to reach its hardest level."""
    for user_id in range(1, 11):
        history: list[Quest] = []
        for n in range(84):
            day = TODAY + timedelta(days=n)
            since = (day - timedelta(days=28)).isoformat()
            past = [q for q in history if q.date >= since]
            week = {q.quest_key for q in past if q.date >= (day - timedelta(days=7)).isoformat()}
            today = quests.generate_quests(
                user_id, day, SETTINGS, recommend.rotation_weights(day, SETTINGS, past),
                recommend.quest_levels(past), tracks_steps=tracks_steps,
            )
            assert len(today) == 3
            chosen = [SPECS[q.quest_key] for q in today if q.quest_key in ROTATING]
            assert not week & {spec.key for spec in chosen if not spec.staple}
            assert sum(spec.moves for spec in chosen) <= 1
            assert len({spec.domain for spec in chosen}) == len(chosen)
            history += [replace(q, status="done") for q in today]
        assert "challenge" in {q.difficulty for q in history}
        assert len({q.quest_key for q in history}) >= 25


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


def test_replacement_uses_the_same_weights_and_keeps_the_day_varied() -> None:
    weights = {**dict.fromkeys(ROTATING, 1.0), "walk_10": 1e12, "breathe_3": 1e9}
    for user_id in range(1, 50):
        # walk_10 is the heaviest, but the day has a quest with movement.
        assigned = {"mood_checkin", "exercise_10", "log_meal"}
        assert quests.can_replace(user_id, TODAY, assigned, 0, weights) == (True, "breathe_3")
        assigned = {"mood_checkin", "log_meal"}
        assert quests.can_replace(user_id, TODAY, assigned, 0, weights) == (True, "walk_10")


def test_goals_and_domains_are_values_of_the_settings_form() -> None:
    html = Path("static/index.html").read_text()

    def offered(name: str) -> set[str]:
        return set(re.findall(rf'name="{name}" value="(\w+)"', html))

    for spec in CATALOGUE:
        assert set(spec.goals) <= {*PRIMARY_GOALS, *offered("secondary-goals")}
        assert set(spec.health_domains) <= offered("health-domains")
    for domain in offered("health-domains"):
        assert any(domain in spec.health_domains for spec in CATALOGUE)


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
            **dict.fromkeys(ROTATING, 1e-8),
            "habit_checkin": 1e12,
            "streak_alive": 1e8,
            "log_meal": 1.0,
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
    # Every read and the replacement score with the same goals and rows.
    assert calls and calls == [(today, "fitness", window)] * len(calls)
