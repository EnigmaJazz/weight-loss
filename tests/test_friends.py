"""Friends (R10): codes, the sharing rules, cheers and the shared plant."""

from datetime import date, datetime, timedelta, timezone

import pytest

import friends
import notifications as notifications_module
from constants import FRIEND_CODE_LENGTH, FRIENDS_MAX
from models import PushResult, SharedPlant
from tests.conftest import make_user, mark_done, register_user

TODAY = date.today()
MONDAY = TODAY - timedelta(days=TODAY.weekday())
GROWTH_KEYS = {"level", "title", "quests_done", "plants", "activity"}


def user_id(app, name):
    return app.state.db.get_user_by_username(name).id


async def new_code(client):
    resp = await client.post("/api/friends/code")
    assert resp.status_code == 201, resp.text
    assert resp.headers["cache-control"] == "no-store"
    return resp.json()["code"]


async def befriend(alice, bob):
    resp = await bob.post("/api/friends", json={"code": await new_code(alice)})
    assert resp.status_code == 201, resp.text


async def only_friend(client):
    [friend] = (await client.get("/api/friends")).json()["friends"]
    return friend


# ---- codes ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_code_shows_the_name_and_then_connects_both(pair):
    alice, bob = pair
    code = await new_code(alice)
    assert len(code) == FRIEND_CODE_LENGTH
    typed = f" {code[:4].lower()}-{code[4:].lower()} "
    check = await bob.post("/api/friends/check", json={"code": typed})
    assert (check.status_code, check.json()) == (200, {"username": "alice"})
    assert (await bob.get("/api/friends")).json()["friends"] == []
    assert (await bob.post("/api/friends", json={"code": typed})).status_code == 201
    assert (await only_friend(alice))["username"] == "bob"
    assert (await only_friend(bob))["username"] == "alice"


@pytest.mark.asyncio
async def test_a_code_works_once(app, pair):
    import httpx

    alice, bob = pair
    code = await new_code(alice)
    assert (await bob.post("/api/friends", json={"code": code})).status_code == 201
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as carol:
        await register_user(carol, "carol")
        assert (await carol.post("/api/friends/check", json={"code": code})).status_code == 404
        assert (await carol.post("/api/friends", json={"code": code})).status_code == 404


@pytest.mark.asyncio
async def test_a_new_code_or_a_removed_code_stops_the_old_one(pair):
    alice, bob = pair
    first = await new_code(alice)
    second = await new_code(alice)
    assert (await bob.post("/api/friends", json={"code": first})).status_code == 404
    assert (await alice.delete("/api/friends/code")).status_code == 200
    assert (await bob.post("/api/friends", json={"code": second})).status_code == 404


@pytest.mark.asyncio
async def test_a_code_stops_after_a_day_and_only_its_hash_is_stored(app, pair):
    alice, bob = pair
    code = await new_code(alice)
    row = app.state.db.conn.execute("SELECT * FROM friend_codes").fetchone()
    assert code not in list(row)
    left = datetime.fromisoformat(row["expires_at"]) - datetime.now(timezone.utc).replace(tzinfo=None)
    assert timedelta(hours=23) < left <= timedelta(hours=24)
    app.state.db.conn.execute("UPDATE friend_codes SET expires_at = '2026-01-01 00:00:00'")
    assert (await bob.post("/api/friends/check", json={"code": code})).status_code == 404
    assert (await bob.post("/api/friends", json={"code": code})).status_code == 404


@pytest.mark.asyncio
async def test_own_code_and_second_friendship_are_refused_and_keep_the_code(pair):
    alice, bob = pair
    code = await new_code(alice)
    assert (await alice.post("/api/friends", json={"code": code})).status_code == 409
    assert (await bob.post("/api/friends", json={"code": code})).status_code == 201
    again = await new_code(alice)
    assert (await bob.post("/api/friends", json={"code": again})).status_code == 409


@pytest.mark.asyncio
async def test_wrong_codes_are_limited(pair):
    alice, bob = pair
    answers = [
        (await bob.post("/api/friends/check", json={"code": "AAAAAAAA"})).status_code
        for _ in range(12)
    ]
    assert answers[0] == 404 and answers[-1] == 429
    # The limit holds for the second endpoint and for a correct code too.
    code = await new_code(alice)
    assert (await bob.post("/api/friends", json={"code": code})).status_code == 429


def test_the_number_of_friends_has_a_limit(app):
    db = app.state.db
    host = make_user(db, "host").id
    for number in range(FRIENDS_MAX + 1):
        guest = make_user(db, f"guest{number}").id
        db.set_friend_code(host, "hash", "2999-01-01 00:00:00")
        result = db.add_friend(guest, "hash", TODAY)
        assert result == ("added" if number < FRIENDS_MAX else "full")


# ---- what a friend sees ------------------------------------------------------


@pytest.mark.asyncio
async def test_a_friend_sees_growth_only_until_activity_is_shared(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    await alice.post("/api/exercise", json={"date": TODAY.isoformat(), "exercise_type": "walk", "duration_min": 25})
    await alice.post("/api/exercise", json={"date": TODAY.isoformat(), "exercise_type": "run", "duration_min": 5})
    before = (MONDAY - timedelta(days=1)).isoformat()
    await alice.post("/api/exercise", json={"date": before, "exercise_type": "run", "duration_min": 90})
    mark_done(app.state.db, user_id(app, "alice"), TODAY, ["log_meal", "mood_checkin"])

    shown = (await only_friend(bob))["progress"]
    assert set(shown) == GROWTH_KEYS
    assert (shown["quests_done"], shown["plants"], shown["activity"]) == (2, 1, None)

    url = f"/api/friends/{user_id(app, 'bob')}"
    assert (await alice.put(url, json={"share_activity": True})).status_code == 200
    shown = (await only_friend(bob))["progress"]
    assert shown["activity"] == {"active_days": 1, "minutes": 30}
    # The choice is only for that direction.
    assert (await only_friend(alice))["progress"]["activity"] is None


@pytest.mark.asyncio
async def test_private_data_never_reaches_a_friend(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    today = TODAY.isoformat()
    await alice.put(f"/api/friends/{user_id(app, 'bob')}", json={"share_activity": True})
    await alice.put("/api/settings", json={"height_cm": 171.3, "target_weight": 61.7})
    await alice.post("/api/weight", json={"date": today, "weight_kg": 93.7})
    await alice.post("/api/meals", json={"date": today, "calories": 1234, "description": "secretfood"})
    await alice.post("/api/mood", json={"date": today, "mood": 1, "note": "secretnote"})
    await alice.post("/api/quiet-day")
    text = (await bob.get("/api/friends")).text
    for secret in ("93.7", "61.7", "171.3", "1234", "secret", "quiet", "rest", "weight", "mood", "example.com", today):
        assert secret not in text, secret
    friend = await only_friend(bob)
    assert set(friend) == {"id", "username", "mine", "progress", "plant", "cheer", "cheered"}
    # Alice's own choices about Bob are hers alone.
    assert friend["mine"] == {"share_activity": False, "paused": False, "cheer_push": True}


@pytest.mark.asyncio
async def test_a_look_at_a_friend_changes_nothing_for_them(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    assert (await only_friend(bob))["progress"]["quests_done"] == 0
    rows = app.state.db.conn.execute("SELECT COUNT(*) FROM quests").fetchone()[0]
    assert rows == 0


@pytest.mark.asyncio
async def test_pause_hides_progress_and_plant_and_says_nothing(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    mark_done(app.state.db, user_id(app, "alice"), TODAY, ["log_meal"])
    url = f"/api/friends/{user_id(app, 'bob')}"
    assert (await alice.put(url, json={"paused": True})).status_code == 200
    seen = await only_friend(bob)
    assert (seen["progress"], seen["plant"]) == (None, None)
    assert "paused" not in str({k: v for k, v in seen.items() if k != "mine"})
    assert seen["mine"]["paused"] is False
    # Alice still sees Bob, because Bob shares with her.
    assert (await only_friend(alice))["progress"] is not None
    await alice.put(url, json={"paused": False})
    assert (await only_friend(bob))["progress"]["quests_done"] == 1


@pytest.mark.asyncio
async def test_remove_ends_both_sides_and_deletes_the_cheers(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    bob_id = user_id(app, "bob")
    await bob.post(f"/api/friends/{user_id(app, 'alice')}/cheer", json={"key": "great"})
    assert (await alice.delete(f"/api/friends/{bob_id}")).status_code == 200
    assert (await alice.get("/api/friends")).json()["friends"] == []
    assert (await bob.get("/api/friends")).json()["friends"] == []
    for table in ("friends", "cheers"):
        assert app.state.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    url = f"/api/friends/{user_id(app, 'alice')}"
    for resp in (
        await bob.put(url, json={"paused": True}),
        await bob.delete(url),
        await bob.post(f"{url}/cheer", json={"key": "great"}),
    ):
        assert (resp.status_code, resp.json()) == (404, {"detail": "friend not found"})


@pytest.mark.asyncio
async def test_a_removed_friend_cannot_come_back_with_an_old_code(app, pair):
    alice, bob = pair
    unused = await new_code(alice)
    await befriend(bob, alice)
    assert (await alice.delete(f"/api/friends/{user_id(app, 'bob')}")).status_code == 200
    assert (await bob.post("/api/friends", json={"code": unused})).status_code == 404


@pytest.mark.asyncio
async def test_a_stranger_gets_the_same_answer_as_for_nobody(app, pair):
    alice, bob = pair
    answers = set()
    for target in (user_id(app, "bob"), 9999):
        url = f"/api/friends/{target}"
        for resp in (
            await alice.put(url, json={"paused": True}),
            await alice.delete(url),
            await alice.post(f"{url}/cheer", json={"key": "great"}),
        ):
            answers.add((resp.status_code, resp.text))
    assert answers == {(404, '{"detail":"friend not found"}')}


@pytest.mark.asyncio
async def test_friends_need_a_session(client):
    for method, url in (
        ("GET", "/api/friends"), ("POST", "/api/friends"), ("POST", "/api/friends/code"),
        ("DELETE", "/api/friends/code"), ("POST", "/api/friends/check"),
        ("PUT", "/api/friends/1"), ("DELETE", "/api/friends/1"), ("POST", "/api/friends/1/cheer"),
    ):
        assert (await client.request(method, url, json={})).status_code == 401


# ---- cheers -----------------------------------------------------------------


@pytest.fixture
def pushes(monkeypatch):
    sent = []

    async def record(db, target, subscriptions, title, body, vapid, notif_type="test"):
        sent.append((target, title, body, notif_type))
        return PushResult(sent=1, expired=[])

    monkeypatch.setattr(notifications_module, "send_to_user", record)
    return sent


@pytest.mark.asyncio
async def test_one_cheer_a_day_reaches_the_friend(app, pair, pushes):
    alice, bob = pair
    await befriend(alice, bob)
    app.state.db.add_subscription(user_id(app, "alice"), "https://push.example.com/alice", "a", "b")
    url = f"/api/friends/{user_id(app, 'alice')}/cheer"
    assert (await bob.post(url, json={"key": "great"})).status_code == 200
    assert (await only_friend(alice))["cheer"] == friends.CHEERS["great"]
    assert (await only_friend(bob))["cheered"] is True
    assert (await only_friend(alice))["cheered"] is False
    assert pushes == [(user_id(app, "alice"), "A cheer from bob", friends.CHEERS["great"], "cheer")]
    assert (await bob.post(url, json={"key": "kind"})).status_code == 409
    assert len(pushes) == 1


@pytest.mark.asyncio
async def test_a_cheer_from_yesterday_is_gone_and_a_new_one_is_possible(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    url = f"/api/friends/{user_id(app, 'alice')}/cheer"
    await bob.post(url, json={"key": "great"})
    app.state.db.conn.execute("UPDATE cheers SET date = ?", ((TODAY - timedelta(days=1)).isoformat(),))
    assert (await only_friend(alice))["cheer"] is None
    assert (await bob.post(url, json={"key": "proud"})).status_code == 200
    assert app.state.db.conn.execute("SELECT COUNT(*) FROM cheers").fetchone()[0] == 1


@pytest.mark.asyncio
async def test_the_receiver_can_turn_off_the_notification(app, pair, pushes):
    alice, bob = pair
    await befriend(alice, bob)
    app.state.db.add_subscription(user_id(app, "alice"), "https://push.example.com/alice", "a", "b")
    await alice.put(f"/api/friends/{user_id(app, 'bob')}", json={"cheer_push": False})
    resp = await bob.post(f"/api/friends/{user_id(app, 'alice')}/cheer", json={"key": "great"})
    assert resp.status_code == 200
    assert pushes == []
    assert (await only_friend(alice))["cheer"] == friends.CHEERS["great"]


@pytest.mark.asyncio
async def test_a_cheer_has_no_free_text(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    url = f"/api/friends/{user_id(app, 'alice')}/cheer"
    assert (await bob.post(url, json={"key": "you are slow"})).status_code == 422
    assert (await bob.post(url, json={"key": "great", "text": "hi"})).status_code == 422
    assert (await only_friend(alice))["cheer"] is None


# ---- the shared plant ----------------------------------------------------------


@pytest.mark.parametrize(
    "count, stage, left",
    [
        (0, 0, 1), (1, 1, 6), (6, 1, 1), (7, 2, 7), (13, 2, 1),
        (14, 3, 6), (19, 3, 1), (20, 4, None), (60, 4, None),
    ],
)
def test_the_shared_plant_grows_with_the_quests_of_both(count, stage, left):
    plant = friends.shared_plant([MONDAY] * count, MONDAY, TODAY)
    assert plant == SharedPlant(stage=stage, grown=1 if stage == 4 else 0, quests_left=left)


def test_plants_in_bloom_stay_counted_and_a_new_week_starts_a_new_one():
    since = MONDAY - timedelta(days=12)  # the Wednesday of two weeks ago
    first, second = since, MONDAY - timedelta(weeks=1)
    days = [first] * 20 + [second] * 19 + [MONDAY] * 2
    plant = friends.shared_plant(days, since, TODAY)
    assert (plant.stage, plant.grown) == (1, 1)


def test_quests_from_before_the_friendship_do_not_grow_the_plant():
    tuesday = date(2026, 12, 22)
    days = [tuesday - timedelta(days=1)] * 20
    assert friends.shared_plant(days, tuesday, tuesday) == SharedPlant(stage=0, grown=0, quests_left=1)
    assert friends.shared_plant([*days, tuesday], tuesday, tuesday) == SharedPlant(stage=1, grown=0, quests_left=6)


@pytest.mark.asyncio
async def test_both_friends_see_the_same_plant(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    for name in ("alice", "bob"):
        mark_done(app.state.db, user_id(app, name), TODAY, ["log_meal", "mood_checkin", "habit_checkin", "exercise_10"])
    plants = [(await only_friend(client))["plant"] for client in pair]
    assert plants == [{"stage": 2, "grown": 0, "quests_left": 6}] * 2
