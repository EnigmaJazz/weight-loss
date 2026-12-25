"""The guards for an app that is open to the internet: the invite code and the
attempt limiter."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import routes
from auth import hash_reset_token
from constants import (
    THROTTLE_FIRST_WAIT_S,
    THROTTLE_FORGET_S,
    THROTTLE_FREE_PER_ACCOUNT,
    THROTTLE_FREE_PER_ADDRESS,
    THROTTLE_MAX_KEYS,
    THROTTLE_MAX_WAIT_S,
)
from tests.conftest import DEFAULT_PASSWORD, INVITE_CODE, register_user
from throttle import Throttle, account_key, address_key


async def _login(
    client: httpx.AsyncClient, username: str, password: str = "wrong-password"
) -> httpx.Response:
    return await client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )


async def _register(
    client: httpx.AsyncClient, **invite: str
) -> httpx.Response:
    body = {"username": "eve", "password": DEFAULT_PASSWORD, "email": "eve@example.com"}
    return await client.post("/api/auth/register", json={**body, **invite})


# ---- limiter ----------------------------------------------------------------


def test_waits_double_up_to_the_limit() -> None:
    throttle = Throttle(free=2)
    assert [throttle.take("k", 0), throttle.take("k", 0)] == [0, 0]
    now, waits = 0.0, []
    for _ in range(8):
        wait = throttle.take("k", now)
        waits.append(wait - 1)
        assert throttle.take("k", now + wait - 2) > 0, "still waiting"
        now += wait
        assert throttle.take("k", now) == 0
    assert waits[:3] == [THROTTLE_FIRST_WAIT_S * n for n in (1, 2, 4)]
    assert waits[-1] == THROTTLE_MAX_WAIT_S


def test_refused_attempts_do_not_make_the_wait_longer() -> None:
    throttle = Throttle(free=1)
    throttle.take("k", 0)
    for _ in range(50):
        assert throttle.take("k", 1) == THROTTLE_FIRST_WAIT_S
    assert throttle.take("k", THROTTLE_FIRST_WAIT_S) == 0


def test_success_and_time_reset_a_key_and_keys_are_separate() -> None:
    throttle = Throttle(free=1)
    throttle.take("a", 0)
    assert throttle.take("a", 0) > 0
    assert throttle.take("b", 0) == 0
    throttle.clear("a")
    assert throttle.take("a", 0) == 0
    throttle.give_back("a")
    assert throttle.take("a", 0) == 0
    assert throttle.take("a", THROTTLE_FORGET_S) == 0
    assert throttle.take("a", THROTTLE_FORGET_S) > 0, "the count starts again at one"


def test_a_flood_of_keys_does_not_grow_the_memory() -> None:
    throttle = Throttle(free=1)
    for n in range(THROTTLE_MAX_KEYS + 50):
        throttle.take(str(n), n)
    assert len(throttle._attempts) <= THROTTLE_MAX_KEYS
    assert throttle.take(str(THROTTLE_MAX_KEYS + 49), THROTTLE_MAX_KEYS + 49) > 0


def test_one_ipv6_network_is_one_client() -> None:
    assert address_key("2001:db8:1:2::1") == address_key("2001:db8:1:2:ffff::9")
    assert address_key("2001:db8:1:2::1") != address_key("2001:db8:1:3::1")
    assert address_key("192.0.2.1") != address_key("192.0.2.2")


# ---- invite code ------------------------------------------------------------


@pytest.mark.asyncio
async def test_registration_needs_the_invite_code(client: httpx.AsyncClient) -> None:
    for invite in ({}, {"invite_code": ""}, {"invite_code": "wröng"}):
        resp = await _register(client, **invite)
        assert (resp.status_code, resp.json()["detail"]) == (403, "wrong invite code")
    assert (await _register(client, invite_code=INVITE_CODE)).status_code == 201


@pytest.mark.asyncio
async def test_registration_is_closed_without_a_configured_code(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "INVITE_CODE", "")
    resp = await _register(client, invite_code="")
    assert (resp.status_code, resp.json()["detail"]) == (403, "registration is closed")


@pytest.mark.asyncio
async def test_a_wrong_code_does_not_show_that_a_username_exists(
    client: httpx.AsyncClient,
) -> None:
    await register_user(client, "eve")
    assert (await _register(client, invite_code="wrong")).status_code == 403


@pytest.mark.asyncio
async def test_invite_code_guesses_are_limited(client: httpx.AsyncClient) -> None:
    for _ in range(THROTTLE_FREE_PER_ADDRESS):
        assert (await _register(client, invite_code="wrong")).status_code == 403
    assert (await _register(client, invite_code=INVITE_CODE)).status_code == 429


# ---- login and password reset -----------------------------------------------


@pytest.mark.asyncio
async def test_wrong_passwords_lock_one_account(client: httpx.AsyncClient) -> None:
    await register_user(client, "alice")
    await register_user(client, "bob")
    for _ in range(THROTTLE_FREE_PER_ACCOUNT):
        assert (await _login(client, "alice")).status_code == 401
    resp = await _login(client, "ALICE", DEFAULT_PASSWORD)
    assert resp.status_code == 429
    assert resp.json()["detail"] == "too many attempts, try again in 1 minute"
    assert int(resp.headers["retry-after"]) <= THROTTLE_FIRST_WAIT_S + 1
    assert (await _login(client, "bob", DEFAULT_PASSWORD)).status_code == 200
    # The session that alice already has keeps working.
    assert (await client.get("/api/auth/me")).status_code == 200


@pytest.mark.asyncio
async def test_unknown_accounts_answer_like_known_ones(
    client: httpx.AsyncClient,
) -> None:
    codes = [
        (await _login(client, "nobody")).status_code
        for _ in range(THROTTLE_FREE_PER_ACCOUNT + 1)
    ]
    assert codes == [401] * THROTTLE_FREE_PER_ACCOUNT + [429]


@pytest.mark.asyncio
async def test_a_correct_password_resets_the_count(client: httpx.AsyncClient) -> None:
    await register_user(client, "alice")
    for _ in range(3):
        for _ in range(THROTTLE_FREE_PER_ACCOUNT - 1):
            assert (await _login(client, "alice")).status_code == 401
        assert (await _login(client, "alice", DEFAULT_PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_one_address_cannot_try_many_accounts(
    client: httpx.AsyncClient,
) -> None:
    codes = [
        (await _login(client, f"user{n}")).status_code
        for n in range(THROTTLE_FREE_PER_ADDRESS + 1)
    ]
    assert codes == [401] * THROTTLE_FREE_PER_ADDRESS + [429]


@pytest.mark.asyncio
async def test_reset_mails_to_one_address_are_limited(
    client: httpx.AsyncClient,
) -> None:
    codes = [
        (
            await client.post(
                "/api/auth/forgot-password", json={"email": "nobody@example.com"}
            )
        ).status_code
        for _ in range(THROTTLE_FREE_PER_ACCOUNT + 1)
    ]
    assert codes == [200] * THROTTLE_FREE_PER_ACCOUNT + [429]


@pytest.mark.asyncio
async def test_a_password_reset_ends_the_wait(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    user_id = await register_user(client, "alice")
    for _ in range(THROTTLE_FREE_PER_ACCOUNT):
        await _login(client, "alice")
    app.state.db.create_reset_token(
        user_id, hash_reset_token("token"), "2999-01-01 00:00:00"
    )
    resp = await client.post(
        "/api/auth/reset-password", json={"token": "token", "password": "new-password1"}
    )
    assert resp.status_code == 200
    assert (await _login(client, "alice", "new-password1")).status_code == 200


@pytest.mark.asyncio
async def test_retries_on_a_waiting_account_do_not_block_the_address(
    client: httpx.AsyncClient,
) -> None:
    await register_user(client, "bob")
    for _ in range(THROTTLE_FREE_PER_ADDRESS + THROTTLE_FREE_PER_ACCOUNT):
        await _login(client, "alice")
    assert (await _login(client, "bob", DEFAULT_PASSWORD)).status_code == 200


@pytest.mark.asyncio
async def test_registrations_with_a_used_name_are_limited(
    client: httpx.AsyncClient,
) -> None:
    await register_user(client, "eve")
    codes = [
        (await _register(client, invite_code=INVITE_CODE)).status_code
        for _ in range(THROTTLE_FREE_PER_ADDRESS + 1)
    ]
    assert codes == [409] * THROTTLE_FREE_PER_ADDRESS + [429]


@pytest.mark.asyncio
async def test_reset_token_guesses_are_limited(client: httpx.AsyncClient) -> None:
    body = {"token": "wrong", "password": "new-password1"}
    codes = [
        (await client.post("/api/auth/reset-password", json=body)).status_code
        for _ in range(THROTTLE_FREE_PER_ADDRESS + 1)
    ]
    assert codes == [422] * THROTTLE_FREE_PER_ADDRESS + [429]


def test_a_long_name_makes_a_short_key() -> None:
    assert len(account_key("login", "x" * 1_000_000)) < 100
    assert account_key("login", "a") != account_key("reset", "a")


@pytest.mark.asyncio
async def test_an_unknown_username_costs_one_password_hash(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def spy(password: str, salt: str, expected: str) -> bool:
        calls.append(salt)
        return False

    monkeypatch.setattr(routes, "verify_password", spy)
    assert (await _login(client, "nobody")).status_code == 401
    assert len(calls) == 1 and calls[0]


@pytest.mark.asyncio
async def test_the_reset_answer_does_not_wait_for_the_mail(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The response is complete before the account lookup starts."""
    await register_user(client, "alice")
    events: list[str] = []

    async def spy(db: object, email: str) -> None:
        events.append("lookup")

    monkeypatch.setattr(routes, "_send_reset_link", spy)

    async def recording(scope: Any, receive: Any, send: Any) -> None:
        async def record(message: Any) -> None:
            events.append(message["type"])
            await send(message)

        await app(scope, receive, record)

    transport = httpx.ASGITransport(app=recording)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        resp = await http.post(
            "/api/auth/forgot-password", json={"email": "alice@example.com"}
        )
    assert resp.status_code == 200
    assert events == ["http.response.start", "http.response.body", "lookup"]
