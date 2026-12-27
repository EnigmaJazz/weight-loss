"""Background scheduler: fires daily/weekly notifications once per period."""

import asyncio
from datetime import date, datetime
from typing import Any

import ai_client
from constants import (
    NOTIFICATION_TYPES,
    SCHEDULER_INTERVAL_SECONDS,
    SUMMARY_ATTEMPTS,
    SUMMARY_READY,
    SUMMARY_TIMEOUT_S,
    get_logger,
)
from database import Database, run_db
from messages import SUMMARY_MESSAGE
from models import NotificationDay, SummaryFacts, User
import notifications
import quests
import weekly_summary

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


async def _write_template(app_state: Any, facts: SummaryFacts) -> str | None:
    """The model's text for the week, or None when it gave no usable one."""
    if not app_state.ai_url:
        return None
    body = weekly_summary.build_request(facts)
    for _ in range(SUMMARY_ATTEMPTS):
        try:
            content = await ai_client.ask(
                app_state.ai_url, app_state.ai_lock, body, SUMMARY_TIMEOUT_S
            )
            return weekly_summary.read_template(content, weekly_summary.phrases(facts))
        except (ai_client.ModelError, TimeoutError, ValueError) as exc:
            logger.warning("no usable weekly summary: %s", type(exc).__name__)
    return None


async def _write_summary(app_state: Any, user: User, now: datetime) -> None:
    """Write one user's summary, and on Sunday tell the user."""
    db: Database = app_state.db
    week = weekly_summary.summary_week(now)
    facts = await run_db(db.weekly_summary_facts, user.id, week, now.date())
    if weekly_summary.is_thin(facts):
        return
    stored = await run_db(db.get_weekly_summary, user.id, week)
    if stored is None or not weekly_summary.fits(stored, weekly_summary.phrases(facts)):
        template = await _write_template(app_state, facts)
        if template is not None:
            await run_db(db.save_weekly_summary, user.id, week, template)
    if now.weekday() != 6 or not (await run_db(db.get_settings, user.id)).summary_push:
        return
    subscriptions = await run_db(db.list_subscriptions, user.id)
    if subscriptions:
        title, body = SUMMARY_MESSAGE
        await notifications.send_to_user(
            db, user.id, subscriptions, title, body, app_state.vapid, notif_type="summary"
        )


async def write_summaries(app_state: Any, now: datetime) -> None:
    """The weekly summaries: on Sunday evening, and on Monday for a text that is
    missing or no longer fits. Each user gets one try on each of the two days."""
    sunday = now.weekday() == 6 and now.time() >= SUMMARY_READY
    if not sunday and now.weekday() != 0:
        return
    db: Database = app_state.db
    today = now.date().isoformat()
    for user in await run_db(db.list_users):
        if await run_db(db.is_notification_sent, user.id, today, "summary"):
            continue
        await run_db(
            db.mark_notification_sent, user.id, today, "summary", f"{now:%Y-%m-%d %H:%M:%S}"
        )
        await _write_summary(app_state, user, now)


async def scheduler_loop(app_state: Any) -> None:
    """Long-running task started in lifespan. This loop boundary is allowed to
    catch broad exceptions so one bad tick never kills the scheduler."""
    while True:
        await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS)
        try:
            await run_due_checks(app_state, datetime.now())
            await write_summaries(app_state, datetime.now())
        except Exception:
            logger.exception("scheduler tick failed")
