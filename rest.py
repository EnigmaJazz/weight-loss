"""Pure planned-rest and recovery rules (R3, R6) — no I/O, trivially unit-testable.

A user can mark today or a future day as a rest day, at most
REST_DAYS_PER_SPAN in any REST_SPAN_DAYS consecutive days. momentum.py and
streaks.py read the marked days, so rest never counts as a lapse. After
RECOVERY_MISSED_DAYS missed days the user gets the recovery quest (quests.py).
"""

from datetime import date, timedelta
from typing import AbstractSet, Optional, Sequence

from constants import (
    RECOVERY_MISSED_DAYS,
    REST_DAYS_PER_SPAN,
    REST_MAX_DAYS_AHEAD,
    REST_SPAN_DAYS,
    RETURN_DAYS,
)


def can_plan(day: date, today: date) -> bool:
    """Whether ``day`` is inside the range a user may mark: today or later."""
    return today <= day <= today + timedelta(days=REST_MAX_DAYS_AHEAD)


def within_limit(day: date, rest_days: AbstractSet[str]) -> bool:
    """Whether adding ``day`` keeps every span of REST_SPAN_DAYS days at
    REST_DAYS_PER_SPAN rest days or fewer."""
    planned = rest_days | {day.isoformat()}
    for back in range(REST_SPAN_DAYS):
        start = day - timedelta(days=back)
        span = {
            (start + timedelta(days=offset)).isoformat()
            for offset in range(REST_SPAN_DAYS)
        }
        if len(span & planned) > REST_DAYS_PER_SPAN:
            return False
    return True


def needs_recovery(
    last_active: Optional[date], today: date, rest_days: AbstractSet[str]
) -> bool:
    """Whether RECOVERY_MISSED_DAYS or more days without activity lie between
    ``last_active`` and ``today``. Rest days are not missed days, and a user
    who was never active has nothing to recover from."""
    if last_active is None:
        return False
    missed = 0
    day = today - timedelta(days=1)
    while day > last_active and missed < RECOVERY_MISSED_DAYS:
        if day.isoformat() not in rest_days:
            missed += 1
        day -= timedelta(days=1)
    return missed >= RECOVERY_MISSED_DAYS


def is_returning(
    last_active: Sequence[Optional[date]], today: date, rest_days: AbstractSet[str]
) -> bool:
    """Whether today is one of the first RETURN_DAYS days after a gap.
    ``last_active`` holds the last active date before today, before yesterday,
    and so on: one for each of those days."""
    return any(
        needs_recovery(active, today - timedelta(days=back), rest_days)
        for back, active in enumerate(last_active[:RETURN_DAYS])
    )
