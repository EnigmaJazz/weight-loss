"""Shared test harness: temp-DB app without a scheduler, stubbed push sending."""

import os
from typing import Iterable, Optional

# The live deployment sets WEIGHT_LOSS_COOKIE_SECURE=true in .env so the
# session cookie carries the Secure flag over HTTPS. httpx test clients talk
# plain http://test, where a Secure cookie is silently dropped and every
# authenticated request would 401. Force the flag off for tests regardless of
# .env (dotenv does not override an already-set env var), keeping the harness
# deterministic.
os.environ["WEIGHT_LOSS_COOKIE_SECURE"] = ""
# Registration needs the invite code; the live code in .env must not matter here.
INVITE_CODE = "test-invite"
os.environ["WEIGHT_LOSS_INVITE_CODE"] = INVITE_CODE
# Tests never call the live model; a test that needs one sets app.state.ai_url.
os.environ["WEIGHT_LOSS_AI_URL"] = ""
os.environ["WEIGHT_LOSS_DICTATION_PROGRAM"] = ""
os.environ["WEIGHT_LOSS_RECIPE_OCR_PYTHON"] = ""
os.environ["WEIGHT_LOSS_SHOP"] = ""
os.environ["WEIGHT_LOSS_CONTENT_BATCH"] = ""

from datetime import date, timedelta

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

import notifications as notifications_module
import quests
from database import Database
from main import create_app, init_app_state
from models import PushResult, PushSubscription, User
from py_vapid import Vapid

DEFAULT_PASSWORD = "password123"
AUTH_USERNAME = "tester"  # the username the auth_client fixture registers
ONBOARDED_USERNAME = "onboarded"  # the username the onboarded_client fixture registers


@pytest_asyncio.fixture
async def app(tmp_path):
    db_path = str(tmp_path / "test.db")
    vapid_path = str(tmp_path / "vapid_keys.json")
    app = create_app(db_path=db_path, vapid_path=vapid_path, start_scheduler=False)
    init_app_state(app, db_path=db_path, vapid_path=vapid_path)
    app.state.packet_list = str(tmp_path / "packet_list.db")  # no file: the scan is off
    yield app


@pytest_asyncio.fixture
async def client(app):
    """Bare client with no session cookie — for auth-flow and 401 tests."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_client(app):
    """Client already registered + logged in as a fresh user (fresh per-test DB,
    so the fixed username never collides). Protected-endpoint tests use this."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post(
            "/api/auth/register",
            json={
                "username": AUTH_USERNAME,
                "password": DEFAULT_PASSWORD,
                "email": f"{AUTH_USERNAME}@example.com",
                "invite_code": INVITE_CODE,
            },
        )
        assert resp.status_code == 201, resp.text
        yield ac


@pytest_asyncio.fixture
async def onboarded_client(app):
    """Client whose user has completed onboarding through the public API
    (PUT /api/settings + POST /api/weight). Phase 3's POST /api/onboarding does
    this atomically; until then tests simulate the wizard via the existing
    endpoints. Routes that assume a ready tracker use this once gating lands."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post(
            "/api/auth/register",
            json={
                "username": ONBOARDED_USERNAME,
                "password": DEFAULT_PASSWORD,
                "email": f"{ONBOARDED_USERNAME}@example.com",
                "invite_code": INVITE_CODE,
            },
        )
        assert resp.status_code == 201, resp.text
        await complete_onboarding_via_api(ac)
        yield ac


@pytest_asyncio.fixture
async def pair(app):
    """Two authenticated clients (alice, bob) on the same app for isolation
    tests: each registers its own account, so each owns an independent session."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as alice, httpx.AsyncClient(transport=transport, base_url="http://test") as bob:
        await register_user(alice, "alice")
        await register_user(bob, "bob")
        yield alice, bob


async def complete_onboarding_via_api(
    client: httpx.AsyncClient,
    *,
    height_cm: float = 175.0,
    weight_kg: float = 80.0,
    target_weight: Optional[float] = 70.0,
    date: str = "2026-08-01",
) -> None:
    """Simulate wizard completion via the existing endpoints: save settings
    (height + target) then log today's first weight entry. Non-2xx responses
    raise so a broken setup fails loudly. Phase 3 replaces this with the
    atomic POST /api/onboarding payload."""
    resp = await client.put(
        "/api/settings",
        json={"height_cm": height_cm, "target_weight": target_weight},
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        "/api/weight", json={"date": date, "weight_kg": weight_kg}
    )
    assert resp.status_code == 201, resp.text


async def register_user(
    client: httpx.AsyncClient, username: str, password: str = DEFAULT_PASSWORD
) -> int:
    """Register a user through the API; returns the new user's id."""
    resp = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "password": password,
            "email": f"{username}@example.com",
            "invite_code": INVITE_CODE,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def auth_user_id(app: FastAPI) -> int:
    """The user id of the account the auth_client fixture registered."""
    user = app.state.db.get_user_by_username(AUTH_USERNAME)
    assert user is not None
    return user.id


def make_user(db: Database, username: str = "user") -> User:
    """Create a user directly in the DB (no API, no scrypt); returns the User."""
    return db.create_user(username, "hash", "salt")


# Six quests of an ordinary week, each of a different domain.
EVERYDAY_KEYS = [
    "exercise_10", "log_meal", "streak_alive", "habit_checkin", "mood_checkin", "log_weight"
]


def mark_done(db: Database, user_id: int, day: date, keys: list[str]) -> None:
    """Insert one quest per key for ``day`` and mark each done (test seeding)."""
    rows = db.insert_quests(
        user_id, day.isoformat(), [quests.draft_for_key(key, day) for key in keys]
    )
    for row in rows:
        db.update_quest_status(user_id, row.id, "done")


def seed_met_week(db: Database, user_id: int, monday: date) -> None:
    """Seed a fully-met week starting at ``monday``: 10+ done quests with three
    Great days (Mon/Tue/Wed), plus a Spark day that must NOT count toward the
    good-days objective. Weekly award and isolation tests reuse this."""
    mark_done(db, user_id, monday, EVERYDAY_KEYS)
    mark_done(
        db,
        user_id,
        monday + timedelta(days=1),
        ["exercise_10", "log_meal", "streak_alive"],
    )
    mark_done(db, user_id, monday + timedelta(days=2), ["habit_checkin"])
    spark_day = monday + timedelta(days=3)
    rows = db.insert_quests(
        user_id,
        spark_day.isoformat(),
        [quests.draft_for_key(key, spark_day) for key in ("mood_checkin", "log_weight")],
    )
    db.update_quest_status(user_id, rows[0].id, "done")


@pytest.fixture(autouse=True)
def stub_push(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Never send a real web push in tests; record calls for assertions."""
    sent: list[dict[str, str]] = []

    async def fake_send_to_all(
        subscriptions: Iterable[PushSubscription],
        title: str,
        body: str,
        vapid: Vapid,
        notif_type: str = "test",
    ) -> PushResult:
        count = 0
        for sub in subscriptions:
            sent.append(
                {"endpoint": sub.endpoint, "title": title, "body": body, "notif_type": notif_type}
            )
            count += 1
        return PushResult(sent=count)

    monkeypatch.setattr(notifications_module, "send_to_all", fake_send_to_all)
    return sent
