"""Pure planned-rest rules (R3) — no I/O, trivially unit-testable.

A user can mark today or a future day as a rest day, at most
REST_DAYS_PER_SPAN in any REST_SPAN_DAYS consecutive days. momentum.py and
streaks.py read the marked days, so rest never counts as a lapse.
"""

from datetime import date, timedelta
from typing import AbstractSet

from constants import REST_DAYS_PER_SPAN, REST_MAX_DAYS_AHEAD, REST_SPAN_DAYS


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
