"""Web Push integration: VAPID key management and sending via pywebpush."""

import asyncio
import json
import os
import random
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Literal

import requests
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid, b64urlencode
from pywebpush import WebPushException, webpush

from constants import (
    DAILY_NOTIFICATION_TYPES,
    QUEST_MESSAGE_DAYS,
    VAPID_SUBJECT,
    get_logger,
)
from database import Database, run_db
from messages import (
    CELEBRATION_MESSAGES,
    LAST_QUEST_MESSAGES,
    NOTIFICATION_MESSAGES,
    OPEN_QUESTS_MESSAGES,
    Message,
)
from models import NotificationDay, PushResult, PushSubscription, Quest
from quest_catalogue import SPECS

logger = get_logger("notifications")

# A push service answers with these when a subscription is gone for good (RFC 8030).
EXPIRED_STATUSES = (404, 410)
# Google also answers 410 for the first seconds of a new subscription, before it
# is ready, so a subscription this new is never expired.
NEW_SUBSCRIPTION_GRACE = timedelta(minutes=10)


def _generate_vapid() -> Vapid:
    vapid = Vapid()
    vapid.generate_keys()
    return vapid


def _vapid_to_payload(vapid: Vapid) -> dict[str, str]:
    if vapid.private_key is None or vapid.public_key is None:
        raise ValueError("VAPID keys must be generated before serialization")
    private_raw = (
        vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    )
    public_raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return {
        "private_key": b64urlencode(private_raw),
        "public_key": b64urlencode(public_raw),
    }


def _vapid_from_payload(payload: dict[str, str]) -> Vapid:
    # py_vapid Vapid.from_raw expects the raw private key as bytes; the
    # persisted payload stores it as a b64url str, so pass bytes or the
    # b64urldecode inside from_raw crashes with TypeError on second boot.
    return Vapid.from_raw(payload["private_key"].encode("ascii"))


def load_or_generate_vapid(vapid_path: str) -> tuple[Vapid, str]:
    """Load persisted VAPID keys or generate + persist them. Returns (vapid, public_key)."""
    if os.path.exists(vapid_path):
        with open(vapid_path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        vapid = _vapid_from_payload(payload)
        logger.info("loaded VAPID keys from %s", vapid_path)
    else:
        vapid = _generate_vapid()
        payload = _vapid_to_payload(vapid)
        with open(vapid_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        logger.info("generated and persisted VAPID keys to %s", vapid_path)
    # Always expose the raw uncompressed EC point (65 bytes) for Web Push.
    # Older persisted payloads stored DER (91 bytes) which pushManager
    # rejects as an invalid applicationServerKey.
    if vapid.public_key is None:
        raise ValueError("VAPID public key is not available")
    public_key = b64urlencode(
        vapid.public_key.public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.UncompressedPoint,
        )
    )
    return vapid, public_key


def _subscription_info(subscription: PushSubscription) -> dict[str, Any]:
    return {
        "endpoint": subscription.endpoint,
        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
    }


def pick_message(notif_type: str, rng: random.Random | None = None) -> tuple[str, str]:
    """Pick one (title, body) variant for a notification type.

    Pass a seeded random.Random for deterministic tests; otherwise random."""
    variants = NOTIFICATION_MESSAGES[notif_type]
    return (rng or random).choice(variants)


def message_for_day(notif_type: str, user_id: int, day: date) -> Message:
    """The scheduled message for ``day``. Each user has a fixed mixed order, so a
    message returns only after all the others. A weekly type moves seven places
    at a time, so the size of a pool must not be a multiple of seven."""
    pool = list(NOTIFICATION_MESSAGES[notif_type])
    random.Random(f"{user_id}:{notif_type}").shuffle(pool)
    return pool[day.toordinal() % len(pool)]


def _quest_message(quests: Sequence[Quest], count: int, turn: int) -> Message:
    """A message that names one of ``quests``; ``count`` is all the open quests."""
    pool = LAST_QUEST_MESSAGES if count == 1 else OPEN_QUESTS_MESSAGES
    title, body = pool[turn % len(pool)]
    quest = quests[turn % len(quests)].title
    return title.format(count=count), body.format(count=count, quest=quest)


def choose_message(notif_type: str, user_id: int, today: NotificationDay) -> Message | None:
    """The scheduled message that fits the user's day, or None when the user
    already did what it asks for, or rests. Each third day it names an open
    quest; the size of a daily pool must not be a multiple of three, or some of
    its messages would never be shown."""
    if notif_type == "reminder" and (today.quiet or today.facts.has_weight):
        return None
    if notif_type == "exercise" and (today.rests or today.facts.exercise_min):
        return None
    turn, offset = divmod(today.day.toordinal(), QUEST_MESSAGE_DAYS)
    if notif_type in DAILY_NOTIFICATION_TYPES and not offset and not today.rests:
        named = [
            quest for quest in today.open_quests
            if notif_type == "tip" or SPECS[quest.quest_key].moves
        ]
        if named:
            return _quest_message(named, len(today.open_quests), turn)
    return message_for_day(notif_type, user_id, today.day)


def pick_celebration(percent: int, rng: random.Random | None = None) -> tuple[str, str]:
    """Pick one (title, body) celebration variant with {percent} interpolated.

    Mirrors pick_message's seeded-RNG determinism; the {percent} placeholder
    is replaced with the just-earned percent wherever it appears (one variant
    carries it in the title)."""
    title, body = (rng or random).choice(CELEBRATION_MESSAGES)
    return title.replace("{percent}", str(percent)), body.replace(
        "{percent}", str(percent)
    )


async def send_celebration(
    db: Database,
    user_id: int,
    subscriptions: list[PushSubscription],
    percent: int,
    vapid: Vapid,
) -> int:
    """Send one checkpoint-earn celebration push to every subscription.

    Tagged "checkpoint" so the service worker renders it as an independent
    notification slot. Returns the successful-send count."""
    title, body = pick_celebration(percent)
    result = await send_to_user(
        db, user_id, subscriptions, title, body, vapid, notif_type="checkpoint"
    )
    return result.sent


def _is_new(subscription: PushSubscription) -> bool:
    created = datetime.fromisoformat(subscription.created_at).replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created < NEW_SUBSCRIPTION_GRACE


def send_push(
    subscription: PushSubscription,
    title: str,
    body: str,
    vapid: Vapid,
    notif_type: str = "test",
) -> Literal["sent", "failed", "expired"]:
    """Send one push notification.

    "expired" means that the push service no longer knows the subscription, so
    no later send can succeed. The notification type becomes the service-worker
    tag so daily tip, weekly weigh-in, and exercise notifications display
    independently instead of collapsing onto the same slot."""
    try:
        webpush(
            subscription_info=_subscription_info(subscription),
            data=json.dumps({"title": title, "body": body, "tag": notif_type}),
            vapid_private_key=vapid,
            vapid_claims={"sub": VAPID_SUBJECT},
            ttl=3600,
        )
        return "sent"
    except (WebPushException, requests.RequestException) as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in EXPIRED_STATUSES and not _is_new(subscription):
            logger.info("push subscription %d expired", subscription.id)
            return "expired"
        logger.warning(
            "webpush failed for endpoint %s", subscription.endpoint, exc_info=True
        )
        return "failed"


async def send_to_all(
    subscriptions: Iterable[PushSubscription],
    title: str,
    body: str,
    vapid: Vapid,
    notif_type: str = "test",
) -> PushResult:
    """Send a notification to every subscription."""
    subs = list(subscriptions)
    outcomes = await asyncio.gather(
        *(
            asyncio.to_thread(send_push, sub, title, body, vapid, notif_type)
            for sub in subs
        )
    )
    return PushResult(
        sent=outcomes.count("sent"),
        expired=[
            sub.endpoint
            for sub, outcome in zip(subs, outcomes, strict=True)
            if outcome == "expired"
        ],
    )


async def send_to_user(
    db: Database,
    user_id: int,
    subscriptions: list[PushSubscription],
    title: str,
    body: str,
    vapid: Vapid,
    notif_type: str = "test",
) -> PushResult:
    """Send to every subscription of one user and delete the expired ones."""
    result = await send_to_all(subscriptions, title, body, vapid, notif_type=notif_type)
    for endpoint in result.expired:
        await run_db(db.remove_subscription, user_id, endpoint)
    return result
