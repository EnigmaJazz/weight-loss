"""PUT /api/auth/password: a logged-in user sets a new password."""

import httpx
import pytest
from fastapi import FastAPI

from auth import hash_reset_token
from constants import THROTTLE_FREE_PER_ACCOUNT, THROTTLE_FREE_PER_ADDRESS
from tests.conftest import AUTH_USERNAME, DEFAULT_PASSWORD, auth_user_id, register_user
from throttle import Throttle

NEW_PASSWORD = "new-password1"


async def _change(
    client: httpx.AsyncClient,
    current: str = DEFAULT_PASSWORD,
    new: str = NEW_PASSWORD,
) -> httpx.Response:
    return await client.put(
        "/api/auth/password", json={"current_password": current, "new_password": new}
    )


async def _login(client: httpx.AsyncClient, password: str) -> int:
    resp = await client.post(
        "/api/auth/login", json={"username": AUTH_USERNAME, "password": password}
    )
    return resp.status_code


@pytest.mark.asyncio
async def test_the_new_password_replaces_the_old_one(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient
) -> None:
    resp = await _change(auth_client)
    assert (resp.status_code, resp.json()) == (200, {"ok": True})
    assert await _login(client, DEFAULT_PASSWORD) == 401
    assert await _login(client, NEW_PASSWORD) == 200


@pytest.mark.asyncio
async def test_only_this_device_stays_logged_in(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient
) -> None:
    assert await _login(client, DEFAULT_PASSWORD) == 200
    assert (await _change(auth_client)).status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await auth_client.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_other_accounts_keep_their_password_and_session(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient, app: FastAPI
) -> None:
    bob = await register_user(client, "bob")
    app.state.db.create_reset_token(bob, "bob-token", "2999-01-01 00:00:00")
    before = app.state.db.get_user_by_username("bob")
    assert (await _change(auth_client)).status_code == 200
    assert app.state.db.get_user_by_username("bob") == before
    assert app.state.db.get_user_by_reset_token("bob-token") == before
    assert (await client.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_an_open_reset_link_ends(
    auth_client: httpx.AsyncClient, app: FastAPI
) -> None:
    app.state.db.create_reset_token(
        auth_user_id(app), hash_reset_token("token"), "2999-01-01 00:00:00"
    )
    assert (await _change(auth_client)).status_code == 200
    resp = await auth_client.post(
        "/api/auth/reset-password", json={"token": "token", "password": "x" * 8}
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_a_refused_change_changes_nothing(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient, app: FastAPI
) -> None:
    before = app.state.db.get_user_by_username(AUTH_USERNAME)
    wrong = await _change(auth_client, current="wrong-password")
    # Not a 401: the app would show the login screen.
    assert (wrong.status_code, wrong.json()["detail"]) == (
        403,
        "the current password is wrong",
    )
    assert (await _change(auth_client, new="short")).status_code == 422
    assert (await _change(client)).status_code == 401  # no session
    assert app.state.db.get_user_by_username(AUTH_USERNAME) == before


@pytest.mark.asyncio
async def test_guesses_are_limited_and_do_not_lock_the_login(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient
) -> None:
    for _ in range(THROTTLE_FREE_PER_ACCOUNT):
        assert (await _change(auth_client, current="wrong")).status_code == 403
    assert (await _change(auth_client)).status_code == 429
    assert await _login(client, DEFAULT_PASSWORD) == 200


@pytest.mark.asyncio
async def test_guesses_do_not_use_the_address_limit_of_the_login(
    auth_client: httpx.AsyncClient, client: httpx.AsyncClient, app: FastAPI
) -> None:
    app.state.account_throttle = Throttle(THROTTLE_FREE_PER_ADDRESS * 2)
    for _ in range(THROTTLE_FREE_PER_ADDRESS + 1):
        assert (await _change(auth_client, current="wrong")).status_code == 403
    assert await _login(client, DEFAULT_PASSWORD) == 200


@pytest.mark.asyncio
async def test_a_correct_change_resets_the_count(auth_client: httpx.AsyncClient) -> None:
    for _ in range(2):
        for _ in range(THROTTLE_FREE_PER_ACCOUNT - 1):
            assert (await _change(auth_client, current="wrong")).status_code == 403
        assert (await _change(auth_client, new=DEFAULT_PASSWORD)).status_code == 200
