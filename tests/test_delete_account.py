"""Delete my account (R10): the password check, and no row stays behind."""

import pytest

from tests.conftest import DEFAULT_PASSWORD, make_user

URL = "/api/auth/delete-account"
# A valid value for each column that the schema checks.
CHECKED = {"kind": "steps", "goal": "quests", "xp_awarded": 40}
# The rows of these tables belong to two users.
BETWEEN = ("friends", "cheers", "meal_shares")


def tables_with(db, column):
    names = [r["name"] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return [n for n in names if column in {c["name"] for c in db.conn.execute(f"PRAGMA table_info({n})")}]


def fill(db, table, user_id):
    """Insert one row for the user, with a valid value in each required column."""
    values = {}
    for column in db.conn.execute(f"PRAGMA table_info({table})"):
        name = column["name"]
        if name == "user_id":
            values[name] = user_id
        elif name in CHECKED:
            values[name] = CHECKED[name]
        elif name == "friend_id":
            values[name] = user_id + 1
        elif name in ("id", "status") or (column["dflt_value"] and column["notnull"]):
            continue
        elif column["notnull"] or column["pk"]:
            values[name] = f"{user_id}" if column["type"] == "TEXT" else user_id
    marks = ", ".join("?" * len(values))
    db.conn.execute(f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})", list(values.values()))


def test_every_table_loses_the_rows_of_that_user_only(app):
    db = app.state.db
    gone, stays, third = (make_user(db, name).id for name in ("gone", "stays", "third"))
    owned = tables_with(db, "user_id")
    assert len(owned) >= 20
    for table in owned:
        fill(db, table, gone)
        if table not in BETWEEN:
            fill(db, table, third)
    db.conn.execute("INSERT INTO friends (user_id, friend_id, since) VALUES (?, ?, 'd')", (stays, gone))
    db.conn.execute("INSERT INTO friends (user_id, friend_id, since) VALUES (?, ?, 'd')", (stays, third))
    db.delete_user(gone)
    for table in owned:
        left = [row["user_id"] for row in db.conn.execute(f"SELECT user_id FROM {table}")]
        assert gone not in left, table
        if table not in BETWEEN:
            assert left == [third], table
    assert [tuple(r) for r in db.conn.execute("SELECT user_id, friend_id FROM friends")] == [(stays, third)]
    assert [user.id for user in db.list_users()] == [stays, third]


@pytest.mark.asyncio
async def test_the_password_is_necessary(app, pair):
    alice, bob = pair
    assert (await alice.post(URL, json={"password": "wrong password"})).status_code == 403
    assert (await alice.post(URL, json={})).status_code == 422
    assert (await alice.get("/api/auth/me")).status_code == 200
    resp = await alice.post(URL, json={"password": DEFAULT_PASSWORD})
    assert (resp.status_code, resp.json()) == (200, {"ok": True})
    assert (await alice.get("/api/auth/me")).status_code == 401
    login = {"username": "alice", "password": DEFAULT_PASSWORD}
    assert (await alice.post("/api/auth/login", json=login)).status_code == 401
    assert (await bob.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_delete_needs_a_session_and_limits_the_guesses(client, auth_client):
    assert (await client.post(URL, json={"password": "x"})).status_code == 401
    answers = [(await auth_client.post(URL, json={"password": "x"})).status_code for _ in range(8)]
    assert answers[0] == 403 and answers[-1] == 429
    right = await auth_client.post(URL, json={"password": DEFAULT_PASSWORD})
    assert right.status_code == 429
