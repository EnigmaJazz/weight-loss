"""Background scheduler: fires daily/weekly notifications once per period."""

import asyncio
from datetime import date, datetime
from typing import Any

from constants import (
    NOTIFICATION_TYPES,
    SCHEDULER_INTERVAL_SECONDS,
    get_logger,
)
from database import Database, run_db
from models import NotificationDay
import notifications
import quests

logger = get_logger("scheduler")


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _due_today(now: datetime, scheduled_time: str) -> bool:
    """True when the current time has reached the "HH:MM" schedule ("" = disabled)."""
    if not scheduled_time:
        return False
    return now.strftime("%H:%M") >= scheduled_time


def _due_this_week(now: datetime, scheduled_time: str, weekday: int | None) -> bool:
    """Weekly gate: time reached AND (no fixed weekday OR today is that weekday).
    Daily types pass weekday=None; weekly types require the matching weekday."""
    if not _due_today(now, scheduled_time):
        return False
    if weekday is None:
        return True
    return now.weekday() == weekday


async def _read_day(db: Database, user_id: int, day: date) -> NotificationDay:
    """The user's day so far. It makes no quests: a user who did not open the app
    today has none, and then no message names one."""
    day_str = day.isoformat()
    facts = await run_db(db.quest_detection_facts, user_id, day_str)
    rows = quests.reconcile(await run_db(db.list_quests_for_date, user_id, day_str), facts)
    return NotificationDay(
        day=day,
        facts=facts,
        rests=day_str in await run_db(db.list_days_off, user_id),
        quiet=await run_db(db.is_quiet_day, user_id, day),
        open_quests=[quest for quest in rows if quest.status == "open"],
    )


async def run_due_checks(app_state: Any, now: datetime) -> int:
    """Send any notification types whose period has arrived for every user.
    Returns the aggregated send count across all users."""
    db: Database = app_state.db
    today = now.date().isoformat()
    tick_time = now.strftime("%Y-%m-%d %H:%M:%S")
    users = await run_db(db.list_users)
    sent_count = 0
    for user in users:
        settings = await run_db(db.get_settings, user.id)
        for notif_type in NOTIFICATION_TYPES:
            if not _due_this_week(
                now, settings.time_for(notif_type), settings.weekday_for(notif_type)
            ):
                continue
            if await run_db(db.is_notification_sent, user.id, today, notif_type):
                continue
            subscriptions = await run_db(db.list_subscriptions, user.id)
            if not subscriptions:
                # Nothing was delivered, so do NOT consume the period's dedupe
                # for THIS user: a send to zero subscribers is a no-op, and
                # marking it sent would silently skip the notification for the
                # rest of the day once the user enables push.
                logger.info(
                    "skipped %s notification for user %s on %s (no subscriptions)",
                    notif_type,
                    user.username,
                    today,
                )
                continue
            message = notifications.choose_message(
                notif_type, user.id, await _read_day(db, user.id, now.date())
            )
            if message is None:
                # The day is settled: a deleted entry must not cause a late message.
                await run_db(
                    db.mark_notification_sent, user.id, today, notif_type, tick_time
                )
                logger.info(
                    "no %s notification needed for user %s on %s",
                    notif_type, user.username, today,
                )
                continue
            title, body = message
            result = await notifications.send_to_user(
                db, user.id, subscriptions, title, body, app_state.vapid, notif_type=notif_type
            )
            if len(result.expired) == len(subscriptions):
                # The same as no subscriptions: the user still gets this one
                # after the app subscribes again.
                continue
            # Persist the tick's own local wall time (not a fresh now()) so
            # sent_at always matches the moment the schedule actually fired.
            await run_db(
                db.mark_notification_sent, user.id, today, notif_type, tick_time
            )
            sent_count += 1
            logger.info(
                "sent %s notification for user %s on %s (%d of %d subscriptions)",
                notif_type,
                user.username,
                today,
                result.sent,
                len(subscriptions),
            )
    return sent_count


async def scheduler_loop(app_state: Any) -> None:
    """Long-running task started in lifespan. This loop boundary is allowed to
    catch broad exceptions so one bad tick never kills the scheduler."""
    while True:
        await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS)
        try:
            await run_due_checks(app_state, datetime.now())
        except Exception:
            logger.exception("scheduler tick failed")
