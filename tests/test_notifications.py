"""Tests for VAPID key persistence and the notification message pools."""

import base64
import random
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

import pytest
import requests

from constants import (
    VAPID_SUBJECT,
    DAILY_NOTIFICATION_TYPES, NOTIFICATION_TYPES, QUEST_MESSAGE_DAYS,
    WEEKLY_NOTIFICATION_TYPES,
)
import notifications as notifications_module
from database import Database
from messages import (
    CELEBRATION_MESSAGES, LAST_QUEST_MESSAGES, NOTIFICATION_MESSAGES, OPEN_QUESTS_MESSAGES,
)
from models import NotificationDay, PushResult, PushSubscription, QuestDetectionFacts
from quest_catalogue import CATALOGUE, SPECS
from notifications import _vapid_from_payload, load_or_generate_vapid
from quests import draft_for_key
from py_vapid import Vapid
from pywebpush import WebPushException


def test_vapid_from_payload_roundtrips_public_key():
    # Regression: _vapid_to_payload persists the private key as a b64url str,
    # but py_vapid Vapid.from_raw expects bytes (it b64urldecodes then
    # hexlifies). Passing the str raises TypeError: can only concatenate str
    # (not "bytes") to str.
    vapid = notifications_module._generate_vapid()
    payload = notifications_module._vapid_to_payload(vapid)

    loaded = _vapid_from_payload(payload)

    assert loaded.public_key is not None
    assert loaded.private_key is not None
    assert vapid.public_key is not None
    assert loaded.private_key.private_numbers().private_value == (
        vapid.private_key.private_numbers().private_value
    )
    # Same keypair round-trips: loaded public point equals original public point.
    from cryptography.hazmat.primitives import serialization

    original_point = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    loaded_point = loaded.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    assert loaded_point == original_point


def test_vapid_to_payload_public_key_is_raw_point():
    # Web Push requires the raw 65-byte uncompressed EC point as the
    # applicationServerKey; a DER SubjectPublicKeyInfo (91 bytes) is rejected
    # by pushManager.subscribe with "The provided applicationServerKey is not
    # valid."
    vapid = notifications_module._generate_vapid()
    payload = notifications_module._vapid_to_payload(vapid)

    raw = base64.urlsafe_b64decode(payload["public_key"] + "==")
    assert len(raw) == 65
    assert raw[0] == 0x04  # uncompressed point marker


def test_load_or_generate_vapid_second_boot(tmp_path):
    # Regression: first boot generates + persists keys; a second boot with the
    # file present must load them (previously crashed with TypeError).
    vapid_path = str(tmp_path / "vapid_keys.json")
    _vapid, public_key = load_or_generate_vapid(vapid_path)
    assert public_key

    again_vapid, again_key = load_or_generate_vapid(vapid_path)
    assert again_key == public_key


def test_load_or_generate_vapid_migrates_legacy_der_key(tmp_path):
    # Old persisted payloads stored the public key as DER (91 bytes). Loading
    # must re-derive the raw 65-byte point so the exposed key is Web Push
    # compatible without regenerating the keypair.
    import json
    import os

    from cryptography.hazmat.primitives import serialization

    vapid = notifications_module._generate_vapid()
    assert vapid.public_key is not None
    legacy_payload = {
        "private_key": notifications_module._vapid_to_payload(vapid)[
            "private_key"
        ],
        "public_key": notifications_module.b64urlencode(
            vapid.public_key.public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        ),
    }
    vapid_path = str(tmp_path / "vapid_keys.json")
    with open(vapid_path, "w", encoding="utf-8") as fh:
        json.dump(legacy_payload, fh)

    loaded, public_key = load_or_generate_vapid(vapid_path)

    raw = base64.urlsafe_b64decode(public_key + "==")
    assert len(raw) == 65
    assert raw[0] == 0x04
    # Same keypair: derived point equals the original point.
    original_point = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    assert raw == original_point


# ---- notification message pools (gamification step 1) -------------------


def test_messages_are_short_enough_for_a_phone_and_all_different():
    assert set(NOTIFICATION_MESSAGES) == set(NOTIFICATION_TYPES)
    for pool in (*NOTIFICATION_MESSAGES.values(), CELEBRATION_MESSAGES):
        assert len({title for title, _ in pool}) == len(pool)
        assert len({body for _, body in pool}) == len(pool)
        for title, body in pool:
            assert 0 < len(title) <= 40
            assert 0 < len(body) <= 110


@pytest.mark.parametrize(
    ("notif_type", "step", "without_repeat"),
    [(kind, 1, 50) for kind in DAILY_NOTIFICATION_TYPES]
    + [(kind, 7, 26) for kind in WEEKLY_NOTIFICATION_TYPES],
)
def test_a_message_returns_only_after_all_the_others(notif_type, step, without_repeat):
    size = len(NOTIFICATION_MESSAGES[notif_type])
    assert size >= without_repeat
    start = date(2026, 12, 27)
    seen = [
        notifications_module.message_for_day(notif_type, 1, start + timedelta(days=step * n))
        for n in range(size + 1)
    ]
    assert len(set(seen[:-1])) == size
    assert seen[-1] == seen[0]


def test_users_get_different_messages_on_the_same_day():
    days = [date(2026, 12, 27) + timedelta(days=n) for n in range(10)]
    first, second = (
        [notifications_module.message_for_day("tip", user, day) for day in days] for user in (1, 2)
    )
    assert first != second


# ---- messages that fit the day ----

QUEST_DAY = date.fromordinal(date(2026, 12, 27).toordinal() // QUEST_MESSAGE_DAYS * QUEST_MESSAGE_DAYS)
OTHER_DAY = QUEST_DAY + timedelta(days=1)


def _day(
    day: date = OTHER_DAY,
    keys: tuple[str, ...] = (),
    rests: bool = False,
    quiet: bool = False,
    **facts: Any,
) -> NotificationDay:
    open_quests = [
        replace(draft_for_key(key, day), id=n) for n, key in enumerate(keys)
    ]
    return NotificationDay(day, QuestDetectionFacts(day.isoformat(), **facts), rests, open_quests, quiet)


@pytest.mark.parametrize(
    ("notif_type", "today", "sent"),
    [
        ("exercise", _day(), True),
        ("exercise", _day(exercise_min=5), False),
        ("exercise", _day(rests=True), False),
        ("exercise", _day(has_weight=True), True),
        ("reminder", _day(), True),
        ("reminder", _day(has_weight=True), False),
        ("reminder", _day(rests=True), True),
        ("reminder", _day(rests=True, quiet=True), False),
        ("exercise", _day(rests=True, quiet=True), False),
        ("tip", _day(rests=True, quiet=True), True),
        ("tip", _day(rests=True, has_weight=True, exercise_min=30), True),
    ],
)
def test_no_message_asks_for_something_that_is_done(notif_type, today, sent):
    message = notifications_module.choose_message(notif_type, 1, today)
    assert (message is not None) is sent


def test_every_third_day_a_message_names_an_open_quest():
    keys = ("log_meal", "exercise_10", "mood_checkin")
    choose = notifications_module.choose_message
    for start in range(10):  # every text and every quest has its turn
        day = QUEST_DAY + timedelta(days=start * QUEST_MESSAGE_DAYS)
        for kind in DAILY_NOTIFICATION_TYPES:
            message = choose(kind, 1, _day(day, keys))
            assert message is not None
            title, body = message
            assert "{" not in title + body
            titles = [SPECS[key].title for key in keys]
            assert any(text in body for text in titles)
            assert kind == "tip" or "Move for 10 minutes" in body
        last = choose("tip", 1, _day(day, ("log_meal",)))
        assert last is not None and "Log a meal" in last[1]
    usual = notifications_module.message_for_day
    assert choose("tip", 1, _day(OTHER_DAY, keys)) == usual("tip", 1, OTHER_DAY)
    assert choose("tip", 1, _day(QUEST_DAY)) == usual("tip", 1, QUEST_DAY)
    assert choose("tip", 1, _day(QUEST_DAY, keys, rests=True)) == usual("tip", 1, QUEST_DAY)
    assert choose("exercise", 1, _day(QUEST_DAY, ("log_meal",))) == usual("exercise", 1, QUEST_DAY)
    assert choose("reminder", 1, _day(QUEST_DAY, keys)) == usual("reminder", 1, QUEST_DAY)


def test_quest_messages_leave_no_usual_message_out():
    for kind in DAILY_NOTIFICATION_TYPES:
        assert len(NOTIFICATION_MESSAGES[kind]) % QUEST_MESSAGE_DAYS
    longest = max(len(spec.title) for spec in CATALOGUE)
    assert longest <= 35
    for title, body in (*LAST_QUEST_MESSAGES, *OPEN_QUESTS_MESSAGES):
        assert "{quest}" in body
        assert len(title) <= 40 and len(body) <= 80


def test_pick_message_returns_pool_member():
    for notif_type in NOTIFICATION_TYPES:
        pool = NOTIFICATION_MESSAGES[notif_type]
        for _ in range(200):
            assert notifications_module.pick_message(notif_type) in pool


def test_pick_message_deterministic_with_seeded_rng():
    # Same seed -> same pick for the same type across repeated calls; a
    # different seed -> a different pick for at least one type (proves the
    # variety is real, not a constant).
    for notif_type in NOTIFICATION_TYPES:
        first = notifications_module.pick_message(notif_type, random.Random(42))
        again = notifications_module.pick_message(notif_type, random.Random(42))
        assert first == again
    seeded_42 = {
        notif_type: notifications_module.pick_message(
            notif_type, random.Random(42)
        )
        for notif_type in NOTIFICATION_TYPES
    }
    seeded_44 = {
        notif_type: notifications_module.pick_message(
            notif_type, random.Random(44)
        )
        for notif_type in NOTIFICATION_TYPES
    }
    assert seeded_42 != seeded_44


# ---- checkpoint celebration pool and picker (checkpoint-celebrations) ------


def test_celebration_pool_contract():
    # Spec: CELEBRATION_MESSAGES has >= 3 (title, body) variants of non-empty
    # strings, >= 3 distinct bodies, every body carries a {percent} placeholder,
    # and titles are emoji-free per the design note.
    assert len(CELEBRATION_MESSAGES) >= 3
    bodies = [body for _, body in CELEBRATION_MESSAGES]
    assert len(set(bodies)) >= 3
    for title, body in CELEBRATION_MESSAGES:
        assert isinstance(title, str) and title
        assert isinstance(body, str) and body
        # Every variant carries the placeholder in title, body, or both.
        assert "{percent}" in f"{title}{body}"
        assert all(ord(ch) < 0x10000 for ch in title)  # no emoji in titles


def test_pick_celebration_deterministic_with_seeded_rng():
    # Spec: same seed + percent -> identical (title, body) across calls.
    first = notifications_module.pick_celebration(25, random.Random(42))
    again = notifications_module.pick_celebration(25, random.Random(42))
    assert first == again
    # Different seed -> the pick can differ for some percent (variety is real).
    picks_42 = {
        percent: notifications_module.pick_celebration(percent, random.Random(42))
        for percent in (10, 25, 50)
    }
    picks_44 = {
        percent: notifications_module.pick_celebration(percent, random.Random(44))
        for percent in (10, 25, 50)
    }
    assert any(picks_42[p] != picks_44[p] for p in (10, 25, 50))


def test_pick_celebration_interpolates_percent():
    # Spec: the returned message must contain the percent and never the raw
    # {percent} token — in the body (most variants) and the title (variant 3).
    title, body = notifications_module.pick_celebration(25, random.Random(1))
    assert "{percent}" not in title and "{percent}" not in body
    assert "25%" in title + body
    # Triangulate with a different percent.
    title50, body50 = notifications_module.pick_celebration(50, random.Random(1))
    assert "{percent}" not in title50 and "{percent}" not in body50
    assert "50%" in title50 + body50


@pytest.mark.asyncio
async def test_send_celebration_passes_checkpoint_type(monkeypatch, tmp_path):
    # Spec: send_celebration must call send_to_all with notif_type="checkpoint"
    # and the picked pool message with {percent} interpolated.
    calls: list[dict[str, Any]] = []

    async def fake_send_to_all(
        subscriptions: Iterable[PushSubscription],
        title: str,
        body: str,
        vapid: Vapid,
        notif_type: str = "test",
    ) -> PushResult:
        calls.append(
            {"title": title, "body": body, "vapid": vapid, "notif_type": notif_type}
        )
        return PushResult(sent=len(list(subscriptions)))

    monkeypatch.setattr(notifications_module, "send_to_all", fake_send_to_all)
    sub = PushSubscription(
        id=1,
        endpoint="https://push.example.com/celeb",
        p256dh="p256",
        auth="auth",
        created_at="2026-01-01 00:00:00",
    )
    vapid = notifications_module._generate_vapid()

    sent = await notifications_module.send_celebration(
        Database(str(tmp_path / "db.sqlite")), 1, [sub], 25, vapid
    )

    assert sent == 1
    assert len(calls) == 1
    assert calls[0]["notif_type"] == "checkpoint"
    assert calls[0]["vapid"] is vapid
    assert "{percent}" not in calls[0]["title"] + calls[0]["body"]
    assert "25%" in calls[0]["title"] + calls[0]["body"]
    assert any(
        calls[0]["title"] == title.replace("{percent}", "25")
        and calls[0]["body"] == body.replace("{percent}", "25")
        for title, body in CELEBRATION_MESSAGES
    )


@pytest.mark.asyncio
async def test_send_to_all_tells_expired_subscriptions_from_other_failures(monkeypatch):
    # conftest stubs send_to_all; this test needs the real one.
    monkeypatch.undo()
    statuses = {"live": None, "gone": 410, "unknown": 404, "busy": 503, "offline": 0, "new": 410}

    def fake_webpush(subscription_info: dict[str, Any], **_kwargs: Any) -> None:
        status = statuses[subscription_info["endpoint"].rsplit("/", 1)[1]]
        if status == 0:
            raise requests.ConnectionError("offline")
        if status:
            response = requests.Response()
            response.status_code = status
            raise WebPushException("Push failed", response=response)

    monkeypatch.setattr(notifications_module, "webpush", fake_webpush)
    subs = [
        PushSubscription(i, f"https://push.example.com/{name}", "p", "a", "2026-01-01")
        for i, name in enumerate(statuses)
    ]
    # Google answers 410 for a few seconds before a new subscription is ready.
    subs[-1].created_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    result = await notifications_module.send_to_all(
        subs, "t", "b", notifications_module._generate_vapid()
    )

    assert result == PushResult(
        sent=1,
        expired=["https://push.example.com/gone", "https://push.example.com/unknown"],
    )


def test_push_contact_has_a_domain_that_apple_accepts():
    """Apple answers 403 BadJwtToken for a contact at localhost."""
    scheme, _, address = VAPID_SUBJECT.partition(":")
    assert scheme == "mailto"
    assert "." in address.partition("@")[2]
