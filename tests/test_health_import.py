"""Health import from a phone (R4): the payload parser, the idempotent store,
the import key, the walk quest and the API."""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import httpx
import pytest
from fastapi import FastAPI

import health_import
import quests
from auth import hash_import_key
from constants import IMPORT_MAX_BODY_BYTES
from database import Database
from models import AppSettings, QuestDetectionFacts
from tests.conftest import auth_user_id, make_user

NOW = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)
LONDON = "Europe/London"  # UTC in December


def _meta(record_id: str) -> dict[str, Any]:
    return {"metadata": {"id": record_id}}


def _steps(start: str, end: str, count: int, **extra: Any) -> dict[str, Any]:
    return {"start_time": start, "end_time": end, "count": count, **extra}


def _walk(start: str, end: str, **extra: Any) -> dict[str, Any]:
    return {"type": "79", "start_time": start, "end_time": end, **extra}


def _parse(zone: str = LONDON, **lists: Any) -> Any:
    return health_import.parse_payload({"timezone": zone, **lists}, NOW)


@pytest.fixture
def db(tmp_path: Any) -> Database:
    database = Database(str(tmp_path / "health.db"))
    database.init_schema()
    return database


def _store(db: Database, user_id: int, **lists: Any) -> None:
    key_hash = f"key-{user_id}"
    if db.get_import_key(user_id) is None:
        db.set_import_key(user_id, key_hash)
    assert db.import_health(user_id, key_hash, _parse(**lists))


def _daily(db: Database, user_id: int, kind: str = "steps") -> dict[str, int]:
    return {d.date: d.value for d in db.list_health_days(user_id, kind, "2000-01-01")}


# ---- parser ----------------------------------------------------------------


def test_day_comes_from_the_phone_zone() -> None:
    item = _steps("2026-12-24T23:00:00Z", "2026-12-25T12:00:00Z", 900)
    assert _parse("Europe/Paris", steps=[item]).samples[0].date == "2026-12-25"
    assert _parse(LONDON, steps=[item]).samples[0].date == "2026-12-24"


@pytest.mark.parametrize("zone", [None, "UTC", "", "No/Such", "../etc/passwd", 7])
def test_unusable_zone_falls_back_to_the_server_zone(zone: Any) -> None:
    start = datetime(2026, 7, 1, 0, 30).astimezone()  # server-local, summer
    end = start + timedelta(hours=1)
    parsed = _parse(
        zone, steps=[_steps(start.isoformat(), end.isoformat(), 10)]
    )
    assert [s.date for s in parsed.samples] == ["2026-07-01"]


def test_steps_accept_a_plain_date() -> None:
    parsed = _parse(steps=[{"date": "2026-12-25", "count": "4321"}])
    sample = parsed.samples[0]
    assert (sample.date, sample.value) == ("2026-12-25", 4321)
    assert sample.end_s - sample.start_s == 24 * 3600


def test_sleep_counts_time_asleep_on_the_wake_date() -> None:
    parsed = _parse(
        sleep=[
            {
                "session_end_time": "2026-12-25T07:00:00Z",
                "duration_seconds": 8 * 3600,
                "stages": [
                    {"stage": "4", "duration_seconds": 7 * 3600},
                    {"stage": "1", "duration_seconds": 1800},
                    {"stage": "7", "duration_seconds": 1800},
                ],
            },
            {"session_end_time": "2026-12-24T07:00:00Z", "duration_seconds": 3600},
        ]
    )
    assert [(s.date, s.value) for s in parsed.samples] == [
        ("2026-12-25", 420),
        ("2026-12-24", 60),
    ]


def test_workout_maps_type_time_and_duration() -> None:
    parsed = _parse(
        "Europe/Paris",
        exercise=[
            _walk("2026-12-25T09:15:00Z", "2026-12-25T09:45:00Z", **_meta("w1")),
            {
                "type": "999",
                "start_time": "2026-12-25T11:00:00Z",
                "end_time": "2026-12-25T11:20:00Z",
            },
        ],
    )
    first, second = parsed.workouts
    assert (first.source_key, first.exercise_type) == ("w1", "walk")
    assert (first.date, first.time, first.duration_min) == ("2026-12-25", "10:15", 30)
    assert second.exercise_type == "other"
    assert second.source_key.startswith("start:")


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "text",
        7,
        [],
        {},
        _steps("2026-12-25T10:00:00", "2026-12-25T11:00:00", 5),  # no offset
        _steps("2026-12-25T11:00:00Z", "2026-12-25T10:00:00Z", 5),  # reversed
        _steps("2026-12-20T00:00:00Z", "2026-12-25T00:00:00Z", 5),  # too long
        _steps("2026-12-27T00:00:00Z", "2026-12-27T01:00:00Z", 5),  # future
        _steps("2026-12-25T10:00:00Z", "2026-12-25T11:00:00Z", 0),
        _steps("2026-12-25T10:00:00Z", "2026-12-25T11:00:00Z", 10**9),
        _steps("2026-12-25T10:00:00Z", "2026-12-25T11:00:00Z", float("inf")),  # type: ignore[arg-type]
        {"date": "not-a-date", "count": 5},
        {"date": 5, "count": 5},
        {"date": "2026-12-25", "count": 5, "metadata": {"id": "\ud800"}},
        {"date": "2026-12-25", "count": 5, "metadata": {"id": 5}},
    ],
)
def test_bad_item_is_skipped_and_the_rest_is_kept(bad: Any) -> None:
    good = _steps("2026-12-25T08:00:00Z", "2026-12-25T09:00:00Z", 100)
    parsed = _parse(steps=[bad, good])
    assert [s.value for s in parsed.samples] == [100]
    assert parsed.skipped == 1


def test_workout_needs_five_full_minutes() -> None:
    parsed = _parse(
        exercise=[
            _walk("2026-12-25T09:00:00Z", "2026-12-25T09:04:59Z"),
            _walk("2026-12-25T09:30:00.5Z", "2026-12-25T09:35:00Z"),
            _walk("2026-12-25T10:00:00Z", "2026-12-25T10:05:00Z"),
        ]
    )
    assert [w.duration_min for w in parsed.workouts] == [5]
    assert parsed.skipped == 2


def test_bad_sleep_workout_and_deletion_are_skipped() -> None:
    parsed = _parse(
        sleep=[
            {"session_end_time": "2026-12-25T07:00:00Z", "duration_seconds": 10**12},
            {
                "session_end_time": "2026-12-25T07:00:00Z",
                "duration_seconds": 600,
                "stages": [{"stage": "1", "duration_seconds": 600}],
            },
        ],
        exercise=[_walk("2026-12-25T09:00:00Z", "2026-12-25T09:03:00Z")],
        deleted=[{"type": "steps"}, {"type": "steps", "id": "\ud800"}],
        steps="not a list",
        heart_rate=[{"bpm": 60}],
    )
    assert (parsed.samples, parsed.workouts, parsed.deleted) == ([], [], [])
    assert parsed.skipped == 5


def _stage(name: str, start: str, end: str) -> dict[str, Any]:
    return {"stage": name, "start_time": start, "end_time": end}


def _iphone_night(*stages: dict[str, Any], uuid: str = "night") -> dict[str, Any]:
    # The length covers the time in bed. The parser must not use it.
    return {
        "session_end_time": "2026-12-25T07:30:00Z",
        "duration_seconds": 9 * 3600,
        "uuid": uuid,
        "stages": list(stages),
    }


IN_BED = _stage("in_bed", "2026-12-24T22:30:00Z", "2026-12-25T07:30:00Z")


@pytest.mark.parametrize(
    ("stages", "minutes"),
    [
        # One block of sleep inside the time in bed.
        ([IN_BED, _stage("sleeping", "2026-12-24T23:00:00Z", "2026-12-25T07:00:00Z")], 480),
        # Stages with half an hour awake between them.
        (
            [
                IN_BED,
                _stage("light", "2026-12-24T23:00:00Z", "2026-12-25T02:00:00Z"),
                _stage("awake", "2026-12-25T02:00:00Z", "2026-12-25T02:30:00Z"),
                _stage("deep", "2026-12-25T02:30:00Z", "2026-12-25T04:00:00Z"),
                _stage("rem", "2026-12-25T04:00:00Z", "2026-12-25T07:00:00Z"),
            ],
            450,
        ),
        # Two apps for one night: a block, and stages with time awake.
        (
            [
                _stage("sleeping", "2026-12-24T23:00:00Z", "2026-12-25T07:00:00Z"),
                _stage("light", "2026-12-24T23:10:00Z", "2026-12-25T06:00:00Z"),
                _stage("awake", "2026-12-25T06:00:00Z", "2026-12-25T06:20:00Z"),
            ],
            460,
        ),
    ],
)
def test_iphone_sleep_counts_only_time_asleep(
    stages: list[dict[str, Any]], minutes: int
) -> None:
    (sample,) = _parse(sleep=[_iphone_night(*stages)]).samples
    assert (sample.date, sample.value, sample.record_id) == ("2026-12-25", minutes, "night")


def test_iphone_time_in_bed_alone_is_not_sleep() -> None:
    parsed = _parse(sleep=[_iphone_night(IN_BED)])
    assert (parsed.samples, parsed.skipped) == ([], 1)


def test_iphone_workout_names_ids_and_deletions() -> None:
    names = ["walking", "running", "functional_strength_training", "swimming", "yoga"]
    parsed = _parse(
        exercise=[
            {
                "type": name,
                "uuid": name,
                "start_time": f"2026-12-25T{hour:02}:00:00Z",
                "end_time": f"2026-12-25T{hour:02}:30:00Z",
            }
            for hour, name in enumerate(names, start=8)
        ],
        deleted_records=[{"type": "exercise", "uuid": "old"}],
        daily_totals=[{"date": "2026-12-25", "distance_meters": 5.0}],
    )
    assert [w.exercise_type for w in parsed.workouts] == ["walk", "run", "gym", "swim", "other"]
    assert [w.source_key for w in parsed.workouts] == names
    assert (parsed.deleted, parsed.skipped) == ([("exercise", "old")], 0)


# ---- store -------------------------------------------------------------------


def test_growing_daily_total_replaces_and_partial_day_does_not(db: Database) -> None:
    user = make_user(db).id
    midnight = "2026-12-25T00:00:00Z"
    for end, count in (("10:00", 2000), ("18:00", 6000), ("18:00", 6000)):
        _store(db, user, steps=[_steps(midnight, f"2026-12-25T{end}:00Z", count)])
    assert _daily(db, user) == {"2026-12-25": 6000}
    # An old payload arrives late, and a window edge gives a part of the day.
    _store(db, user, steps=[_steps(midnight, "2026-12-25T10:00:00Z", 2000)])
    _store(
        db,
        user,
        steps=[_steps("2026-12-25T15:00:00Z", "2026-12-25T18:00:00Z", 900)],
    )
    assert _daily(db, user) == {"2026-12-25": 6000}
    # The same interval with a corrected total wins.
    _store(db, user, steps=[_steps(midnight, "2026-12-25T18:00:00Z", 5500)])
    assert _daily(db, user) == {"2026-12-25": 5500}


@pytest.mark.parametrize(
    ("first", "second", "total"),
    [
        # The next sync came late, so its window cut the start of the day.
        (("23T00:00:00Z", "23T20:00:00Z", 8000), ("23T15:00:00Z", "24T00:00:00Z", 3000), 8000),
        # The phone went from Paris to London.
        (("23T00:00:00+01:00", "23T18:00:00+01:00", 8000), ("23T00:00:00Z", "23T19:00:00Z", 9000), 9000),
    ],
)
def test_partly_overlapping_totals_never_add_up(
    db: Database, first: Any, second: Any, total: int
) -> None:
    user = make_user(db).id
    for start, end, count in (first, second, first, second):
        _store(db, user, steps=[_steps(f"2026-12-{start}", f"2026-12-{end}", count)])
    assert sum(_daily(db, user).values()) == total


def _sleep_item(end: str, hours: float, awake: float = 0) -> dict[str, Any]:
    stages = [{"stage": "1", "duration_seconds": int(awake * 3600)}]
    return {
        "session_end_time": f"2026-12-25T{end}:00Z",
        "duration_seconds": int(hours * 3600),
        "stages": stages if awake else [],
    }


def test_overlapping_sleep_counts_the_most_time_asleep_and_naps_add(
    db: Database,
) -> None:
    user = make_user(db).id
    night, restless = _sleep_item("07:00", 7), _sleep_item("07:10", 8, awake=5)
    for items in ([night, restless], [restless, night]):
        _store(db, user, sleep=items)
        assert _daily(db, user, "sleep") == {"2026-12-25": 420}
    for awake in (0, 2):  # the same session from a second app
        _store(db, user, sleep=[_sleep_item("07:00", 7, awake=awake)])
        assert _daily(db, user, "sleep") == {"2026-12-25": 420}
    _store(db, user, sleep=[_sleep_item("15:00", 0.5)])
    assert _daily(db, user, "sleep") == {"2026-12-25": 450}


def test_iphone_daily_total_replaces_the_records_of_its_day(db: Database) -> None:
    user_id = make_user(db).id
    records = [
        _steps("2026-12-20T09:00:00Z", "2026-12-20T09:10:00Z", 700, uuid="a"),
        _steps("2026-12-25T09:00:00Z", "2026-12-25T09:10:00Z", 900, uuid="b"),
        _steps("2026-12-25T09:05:00Z", "2026-12-25T09:20:00Z", 950, uuid="c"),
    ]
    for total in (1200, 4800):
        _store(
            db,
            user_id,
            steps=records,
            daily_totals=[{"date": "2026-12-25", "steps": total}],
        )
        # The 20th is older than the totals, so its records count.
        assert _daily(db, user_id) == {"2026-12-20": 700, "2026-12-25": total}


def test_iphone_night_that_grows_is_replaced(db: Database) -> None:
    user_id = make_user(db).id
    for end, minutes in (("03:00", 240), ("07:00", 480), ("07:00", 480)):
        stage = _stage("sleeping", "2026-12-24T23:00:00Z", f"2026-12-25T{end}:00Z")
        _store(db, user_id, sleep=[_iphone_night(IN_BED, stage)])
        assert _daily(db, user_id, "sleep") == {"2026-12-25": minutes}


def test_neighbouring_intervals_add_up(db: Database) -> None:
    user = make_user(db).id
    hours = [
        _steps(f"2026-12-25T{h:02d}:00:00Z", f"2026-12-25T{h + 1:02d}:00:00Z", 100)
        for h in range(8, 12)
    ]
    _store(db, user, steps=hours)
    _store(db, user, steps=hours)
    assert _daily(db, user) == {"2026-12-25": 400}


def test_edited_and_deleted_step_record(db: Database) -> None:
    user = make_user(db).id
    first = _steps("2026-12-25T08:00:00Z", "2026-12-25T09:00:00Z", 100, **_meta("s1"))
    moved = _steps("2026-12-25T10:00:00Z", "2026-12-25T10:30:00Z", 70, **_meta("s1"))
    _store(db, user, steps=[first])
    _store(db, user, steps=[moved])
    assert _daily(db, user) == {"2026-12-25": 70}
    _store(db, user, deleted=[{"type": "steps", "id": "s1"}])
    assert _daily(db, user) == {}


WALK_1 = _walk("2026-12-25T09:00:00Z", "2026-12-25T09:30:00Z", **_meta("w1"))
WALK_1_LONGER = _walk("2026-12-25T09:00:00Z", "2026-12-25T09:50:00Z", **_meta("w1"))


def _minutes(db: Database, user_id: int) -> list[int]:
    return [e.duration_min for e in db.list_exercise(user_id)]


def test_resent_workout_is_stored_once_and_follows_phone_edits(db: Database) -> None:
    user = make_user(db).id
    _store(db, user, exercise=[WALK_1])
    _store(db, user, exercise=[WALK_1])
    assert _minutes(db, user) == [30]
    _store(db, user, exercise=[WALK_1_LONGER])
    assert _minutes(db, user) == [50]


def test_resend_keeps_the_users_edit_and_deletion(db: Database) -> None:
    user = make_user(db).id
    _store(db, user, exercise=[WALK_1])
    entry = db.list_exercise(user)[0]
    db.update_exercise(user, entry.id, entry.date, entry.time, "run", 45)
    _store(db, user, exercise=[WALK_1])
    _store(db, user, exercise=[WALK_1_LONGER])
    phone_rewrite = {
        "deleted": [{"type": "exercise", "id": "w1"}],
        "exercise": [{**WALK_1, **_meta("w2")}],
    }
    _store(db, user, **phone_rewrite)
    assert _minutes(db, user) == [45]
    db.delete_exercise(user, entry.id)
    _store(db, user, exercise=[WALK_1])
    _store(db, user, exercise=[WALK_1_LONGER])
    _store(db, user, **phone_rewrite)
    assert _minutes(db, user) == []


def test_edit_back_to_the_imported_values_still_wins(db: Database) -> None:
    user = make_user(db).id
    _store(db, user, exercise=[WALK_1])
    entry = db.list_exercise(user)[0]
    for minutes in (40, 30):
        db.update_exercise(
            user, entry.id, entry.date, entry.time, entry.exercise_type, minutes
        )
    _store(db, user, exercise=[WALK_1_LONGER])
    _store(db, user, deleted=[{"type": "exercise", "id": "w1"}])
    assert _minutes(db, user) == [30]


def test_phone_edit_into_another_workout_is_ignored(db: Database) -> None:
    user = make_user(db).id
    second = _walk("2026-12-25T09:40:00Z", "2026-12-25T10:00:00Z", **_meta("w2"))
    _store(db, user, exercise=[WALK_1, second])
    _store(db, user, exercise=[WALK_1_LONGER])
    assert sorted(_minutes(db, user)) == [20, 30]


def test_same_workout_from_two_apps_counts_once(db: Database) -> None:
    user = make_user(db).id
    other = _walk("2026-12-25T09:02:00Z", "2026-12-25T09:31:00Z", **_meta("other"))
    later = _walk("2026-12-25T09:30:00Z", "2026-12-25T09:40:00Z", **_meta("later"))
    _store(db, user, exercise=[WALK_1, other])
    assert _minutes(db, user) == [30]
    _store(db, user, exercise=[later])
    assert sorted(_minutes(db, user)) == [10, 30]


def test_workout_logged_by_hand_counts_next_to_the_import(db: Database) -> None:
    user = make_user(db).id
    db.insert_exercise(user, "2026-12-25", "walk", 30, "09:00")
    _store(db, user, exercise=[WALK_1])
    assert _minutes(db, user) == [30, 30]


def test_import_stores_nothing_when_the_key_stops_meanwhile(db: Database) -> None:
    user = make_user(db).id
    batch = _parse(steps=[{"date": "2026-12-25", "count": 100}])
    db.set_import_key(user, "old")
    db.set_import_key(user, "new")
    assert not db.import_health(user, "old", batch)
    db.delete_import_key(user)
    assert not db.import_health(user, "new", batch)
    assert _daily(db, user) == {}


def test_detection_completes_only_an_open_quest(db: Database) -> None:
    user = make_user(db).id
    draft = quests.draft_for_key("walk_5000", date(2026, 12, 25))
    quest = db.insert_quests(user, "2026-12-25", [draft])[0]
    assert quest.id is not None
    db.update_quest_status(user, quest.id, "skipped")
    assert not db.complete_detected_quest(user, quest.id)
    db.update_quest_status(user, quest.id, "open")
    assert db.complete_detected_quest(user, quest.id)
    stored = db.get_quest(user, quest.id)
    assert stored is not None
    assert (stored.status, stored.source) == ("done", "detected")
    assert stored.completed_at


def test_deleted_workout_can_return_under_a_new_id(db: Database) -> None:
    user = make_user(db).id
    _store(db, user, exercise=[WALK_1])
    again = {**WALK_1, **_meta("w2")}
    _store(db, user, deleted=[{"type": "exercise", "id": "w1"}], exercise=[again])
    assert _minutes(db, user) == [30]
    _store(db, user, deleted=[{"type": "exercise", "id": "w2"}])
    assert _minutes(db, user) == []


def test_users_do_not_touch_each_other(db: Database) -> None:
    alice, bob = make_user(db, "alice").id, make_user(db, "bob").id
    steps = [{"date": "2026-12-25", "count": 100, **_meta("s1")}]
    for user in (alice, bob):
        _store(db, user, steps=steps, exercise=[WALK_1])
    _store(
        db,
        bob,
        deleted=[{"type": "exercise", "id": "w1"}, {"type": "steps", "id": "s1"}],
    )
    assert (_minutes(db, alice), _daily(db, alice)) == ([30], {"2026-12-25": 100})
    assert (_minutes(db, bob), _daily(db, bob)) == ([], {})


# ---- walk quest --------------------------------------------------------------


def test_walk_quest_needs_imported_steps() -> None:
    days = [date(2026, 12, 1) + timedelta(days=n) for n in range(60)]
    settings = AppSettings()

    def picks(tracks_steps: bool) -> set[str]:
        return {
            key
            for day in days
            for key in quests.selected_keys(
                1, day, settings, tracks_steps=tracks_steps
            )
        }

    assert "walk_5000" not in picks(False)
    assert "walk_5000" in picks(True)
    others = {"exercise_10", "log_meal", "streak_alive", "habit_checkin"}
    assert quests.can_replace(1, days[0], others, 0) == (False, None)
    assert quests.can_replace(1, days[0], others, 0, tracks_steps=True) == (
        True,
        "walk_5000",
    )


def test_walk_quest_completes_at_five_thousand_steps() -> None:
    day = "2026-12-25"
    assert "walk_5000" not in quests.detect(QuestDetectionFacts(day, steps=4999))
    # Steps alone are not a log entry, so nothing else completes.
    assert quests.detect(QuestDetectionFacts(day, steps=5000)) == {"walk_5000"}


def test_tracks_steps_only_while_the_phone_sends(db: Database) -> None:
    user = make_user(db).id
    _store(db, user, steps=[{"date": "2026-12-20", "count": 10}])
    assert db.tracks_steps(user, date(2026, 12, 27))
    assert not db.tracks_steps(user, date(2026, 12, 28))


# ---- API ---------------------------------------------------------------------


async def _new_key(client: httpx.AsyncClient) -> str:
    resp = await client.post("/api/import-key")
    assert resp.status_code == 201, resp.text
    assert resp.headers["cache-control"] == "no-store"
    return resp.json()["key"]


async def _push(
    client: httpx.AsyncClient, key: Optional[str], **payload: Any
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {key}"} if key is not None else {}
    return await client.post("/api/health/import", json=payload, headers=headers)


@pytest.mark.asyncio
async def test_key_lifecycle(auth_client: httpx.AsyncClient, app: FastAPI) -> None:
    empty = {"active": False, "created_at": None, "last_used_at": None}
    assert (await auth_client.get("/api/import-key")).json() == empty
    old = await _new_key(auth_client)
    assert (await _push(auth_client, old)).status_code == 200
    state = (await auth_client.get("/api/import-key")).json()
    assert state["active"] and state["last_used_at"]
    assert "key" not in state
    with app.state.db._tx() as conn:
        stored = conn.execute("SELECT key_hash FROM import_keys").fetchone()
    assert stored["key_hash"] == hash_import_key(old) != old

    new = await _new_key(auth_client)
    assert (await _push(auth_client, old)).status_code == 401
    assert (await _push(auth_client, new)).status_code == 200
    assert (await auth_client.delete("/api/import-key")).json() == empty
    assert (await _push(auth_client, new)).status_code == 401


@pytest.mark.asyncio
async def test_import_needs_the_key_and_the_key_opens_nothing_else(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient
) -> None:
    key = await _new_key(auth_client)
    # A session cookie is not enough, and a bad body does not matter without a key.
    assert (await _push(auth_client, None)).status_code == 401
    for header in ("", "Bearer", "Bearer ", f"Basic {key}", "Bearer wrong"):
        resp = await client.post(
            "/api/health/import", content=b"{", headers={"Authorization": header}
        )
        assert resp.status_code == 401, header
    bearer = {"Authorization": f"Bearer {key}"}
    for path in ("/api/health", "/api/import-key", "/api/exercise", "/api/settings"):
        assert (await client.get(path, headers=bearer)).status_code == 401, path


@pytest.mark.asyncio
async def test_bad_bodies(auth_client: httpx.AsyncClient) -> None:
    headers = {"Authorization": f"Bearer {await _new_key(auth_client)}"}
    for body, status in (
        (b"{", 422),
        (b"[]", 422),
        (b"\xff\xfe\xfa", 422),
        (b"[" * 200_000, 422),
        (b" " * (IMPORT_MAX_BODY_BYTES + 1), 413),
    ):
        resp = await auth_client.post(
            "/api/health/import", content=body, headers=headers
        )
        assert resp.status_code == status, body[:10]


@pytest.mark.asyncio
async def test_import_feeds_charts_exercise_and_quests(
    auth_client: httpx.AsyncClient, app: FastAPI
) -> None:
    today = date.today().isoformat()
    user_id = auth_user_id(app)
    db: Database = app.state.db
    drafts = [
        quests.draft_for_key(key, date.today())
        for key in ("mood_checkin", "walk_5000", "exercise_10")
    ]
    db.insert_quests(user_id, today, drafts)
    key = await _new_key(auth_client)
    # Midday yesterday is in the past at any time of day.
    noon = datetime.combine(date.today() - timedelta(days=1), datetime.min.time())
    start = noon.replace(hour=12).astimezone()
    payload = {
        "steps": [{"date": today, "count": 5200}, "bad"],
        "sleep": [
            {"session_end_time": start.isoformat(), "duration_seconds": 5400}
        ],
        "exercise": [
            _walk(start.isoformat(), (start + timedelta(minutes=25)).isoformat())
        ],
    }
    resp = await _push(auth_client, key, **payload)
    assert resp.json() == {
        "test": False,
        "steps": 1,
        "sleep": 1,
        "exercise": 1,
        "deleted": 0,
        "skipped": 1,
    }
    # The import itself completes the quest; no page read is needed.
    status = {q.quest_key: q.status for q in db.list_quests_for_date(user_id, today)}
    assert status == {"mood_checkin": "open", "walk_5000": "done", "exercise_10": "open"}
    assert (await auth_client.get("/api/xp")).json()["total_xp"] == 40
    yesterday = start.date().isoformat()
    assert (await auth_client.get("/api/health")).json() == {
        "steps": [{"date": today, "count": 5200}],
        "sleep": [{"date": yesterday, "minutes": 90}],
    }
    entries = (await auth_client.get("/api/exercise")).json()["entries"]
    assert [(e["date"], e["duration_min"]) for e in entries] == [(yesterday, 25)]


@pytest.mark.asyncio
async def test_import_completes_yesterdays_quest_and_creates_none(
    auth_client: httpx.AsyncClient, app: FastAPI
) -> None:
    user_id = auth_user_id(app)
    db: Database = app.state.db
    day = date.today() - timedelta(days=1)
    db.insert_quests(user_id, day.isoformat(), [quests.draft_for_key("walk_5000", day)])
    key = await _new_key(auth_client)
    await _push(auth_client, key, steps=[{"date": day.isoformat(), "count": 9000}])
    rows = db.list_quests_for_date(user_id, day.isoformat())
    assert [(q.status, q.source) for q in rows] == [("done", "detected")]
    assert db.list_quests_for_date(user_id, date.today().isoformat()) == []


@pytest.mark.asyncio
async def test_connection_test_stores_nothing(auth_client: httpx.AsyncClient) -> None:
    key = await _new_key(auth_client)
    steps = [{"date": date.today().isoformat(), "count": 8000}]
    resp = await _push(auth_client, key, test=True, steps=steps)
    assert (resp.json()["test"], resp.json()["steps"]) == (True, 1)
    assert (await auth_client.get("/api/health")).json() == {"steps": [], "sleep": []}


@pytest.mark.asyncio
async def test_import_goes_to_the_owner_of_the_key(
    pair: tuple[httpx.AsyncClient, httpx.AsyncClient],
) -> None:
    alice, bob = pair
    key = await _new_key(alice)
    await _new_key(bob)
    # Sent over bob's session: the key decides, not the cookie.
    steps = [{"date": date.today().isoformat(), "count": 700}]
    assert (await _push(bob, key, steps=steps)).status_code == 200
    assert len((await alice.get("/api/health")).json()["steps"]) == 1
    assert (await bob.get("/api/health")).json()["steps"] == []
