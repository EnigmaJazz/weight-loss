"""Shared meals: a copy of one meal, sent by hand to one friend."""

from datetime import date, timedelta

import pytest

import notifications as notifications_module
from constants import MEAL_SHARE_DAYS, MEAL_SHARES_PER_DAY
from models import PushResult
from tests.conftest import register_user
from tests.test_friends import befriend, user_id

TODAY = date.today()


@pytest.fixture
def pushes(monkeypatch):
    sent = []

    async def record(db, target, subscriptions, title, body, vapid, notif_type="test"):
        sent.append((target, title, body, notif_type))
        return PushResult(sent=1, expired=[])

    monkeypatch.setattr(notifications_module, "send_to_user", record)
    return sent


async def log_meal(client, **fields):
    meal = {"date": TODAY.isoformat(), "calories": 900, "description": "Chilli", "time": "18:30"} | fields
    resp = await client.post("/api/meals", json=meal)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def send(app, client, meal_id, to="bob", **fields):
    return await client.post(f"/api/friends/{user_id(app, to)}/meal", json={"meal_id": meal_id} | fields)


async def waiting(client):
    return (await client.get("/api/meal-shares")).json()["shares"]


@pytest.mark.asyncio
async def test_a_friend_gets_a_copy_of_one_portion_and_nothing_is_logged(app, pair, pushes):
    alice, bob = pair
    await befriend(alice, bob)
    app.state.db.add_subscription(user_id(app, "bob"), "https://push.example.com/bob", "a", "b")
    await log_meal(alice, description="Private snack")
    meal = await log_meal(alice, nutrients={"protein": 30})  # a friend never sees these
    resp = await send(app, alice, meal, portions=1.5)
    assert (resp.status_code, resp.json()) == (201, {"ok": True})
    [share] = await waiting(bob)
    assert share.pop("id")
    assert share == {
        "username": "alice", "name": "Chilli", "calories": 600,
        "date": TODAY.isoformat(), "time": "18:30",
    }
    assert (await bob.get("/api/meals")).json()["entries"] == []
    assert await waiting(alice) == []
    assert pushes == [(user_id(app, "bob"), "alice shared a meal", "Open the app to see it.", "meal_share")]


@pytest.mark.asyncio
async def test_an_answer_removes_the_meal_and_the_sender_cannot_see_it(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    meal = await log_meal(alice)
    await send(app, alice, meal)
    [share] = await waiting(bob)
    url = f"/api/meal-shares/{share['id']}"
    before = (await send(app, alice, meal)).json()
    assert (await alice.delete(url)).status_code == 404
    assert (await bob.delete(url)).status_code == 200
    assert (await bob.delete(url)).status_code == 404
    again = await send(app, alice, meal)
    assert (again.status_code, again.json()) == (409, before)
    assert await waiting(bob) == []


@pytest.mark.asyncio
async def test_only_an_own_recent_meal_goes_to_a_friend(app, pair):
    alice, bob = pair
    meal = await log_meal(alice)
    assert (await send(app, alice, meal)).status_code == 404  # not friends yet
    await befriend(alice, bob)
    assert (await send(app, bob, meal, to="alice")).status_code == 404
    assert (await send(app, alice, meal, to="alice")).status_code == 404
    for days, status in ((1, 201), (2, 409), (-1, 409)):
        other = await log_meal(alice, date=(TODAY - timedelta(days=days)).isoformat())
        assert (await send(app, alice, other)).status_code == status, days
    for portions in (0, 21, "many"):
        assert (await send(app, alice, meal, portions=portions)).status_code == 422


@pytest.mark.asyncio
async def test_the_copy_does_not_follow_the_entry_but_goes_with_it(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    meal = await log_meal(alice, description="x" * 100)
    await send(app, alice, meal)
    await alice.put(f"/api/meals/{meal}", json={"date": TODAY.isoformat(), "calories": 100, "description": "Secret"})
    [share] = await waiting(bob)
    assert (share["name"], share["calories"]) == ("x" * 60, 900)
    await alice.delete(f"/api/meals/{meal}")
    assert await waiting(bob) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("sender_acts", [True, False])
@pytest.mark.parametrize("act", ["pause", "remove"])
async def test_a_pause_or_the_end_deletes_the_meals_that_wait(app, pair, act, sender_acts):
    alice, bob = pair
    await befriend(alice, bob)
    await send(app, alice, await log_meal(alice))
    actor, other = (alice, "bob") if sender_acts else (bob, "alice")
    url = f"/api/friends/{user_id(app, other)}"
    await (actor.put(url, json={"paused": True}) if act == "pause" else actor.delete(url))
    assert await waiting(bob) == []


@pytest.mark.asyncio
async def test_a_second_send_does_not_show_that_the_friend_paused(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    meal = await log_meal(alice)
    await send(app, alice, meal)
    url = f"/api/friends/{user_id(app, 'alice')}"
    await bob.put(url, json={"paused": True})
    again = await send(app, alice, meal)
    assert (again.status_code, again.json()["detail"]) == (409, "you sent this meal already")
    await bob.put(url, json={"paused": False})
    assert await waiting(bob) == []


@pytest.mark.asyncio
async def test_a_paused_friend_gets_nothing_and_the_sender_does_not_learn_it(app, pair, pushes):
    alice, bob = pair
    await befriend(alice, bob)
    app.state.db.add_subscription(user_id(app, "bob"), "https://push.example.com/bob", "a", "b")
    await bob.put(f"/api/friends/{user_id(app, 'alice')}", json={"paused": True})
    resp = await send(app, alice, await log_meal(alice))
    assert (resp.status_code, resp.json()) == (201, {"ok": True})
    assert (await waiting(bob), pushes) == ([], [])
    # The user who paused cannot send either, and is told why.
    mine = await send(app, bob, await log_meal(bob), to="alice")
    assert (mine.status_code, mine.json()["detail"]) == (409, "you paused sharing with this friend")


@pytest.mark.asyncio
async def test_the_receiver_can_turn_off_the_notification(app, pair, pushes):
    alice, bob = pair
    await befriend(alice, bob)
    app.state.db.add_subscription(user_id(app, "bob"), "https://push.example.com/bob", "a", "b")
    await bob.put(f"/api/friends/{user_id(app, 'alice')}", json={"cheer_push": False})
    await send(app, alice, await log_meal(alice))
    assert len(await waiting(bob)) == 1
    assert pushes == []


@pytest.mark.asyncio
async def test_a_meal_without_an_answer_expires(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    await send(app, alice, await log_meal(alice))
    for days, left in ((MEAL_SHARE_DAYS, 1), (MEAL_SHARE_DAYS + 1, 0)):
        app.state.db.conn.execute("UPDATE meal_shares SET sent_on = ?", ((TODAY - timedelta(days=days)).isoformat(),))
        assert len(await waiting(bob)) == left


@pytest.mark.asyncio
async def test_the_number_of_meals_a_day_has_a_limit(app, pair):
    alice, bob = pair
    await befriend(alice, bob)
    answers = []
    for _ in range(MEAL_SHARES_PER_DAY + 1):
        meal = await log_meal(alice)
        answers.append((await send(app, alice, meal)).status_code)
        await alice.delete(f"/api/meals/{meal}")  # a deleted entry still counts
    assert answers == [201] * MEAL_SHARES_PER_DAY + [409]


@pytest.mark.asyncio
async def test_a_third_user_sees_nothing(app, pair, client):
    alice, bob = pair
    await befriend(alice, bob)
    await send(app, alice, await log_meal(alice))
    [share] = await waiting(bob)
    assert (await client.get("/api/meal-shares")).status_code == 401
    await register_user(client, "carol")
    assert await waiting(client) == []
    assert (await client.delete(f"/api/meal-shares/{share['id']}")).status_code == 404
