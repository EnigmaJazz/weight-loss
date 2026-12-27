"""Pure rules for a light day (R6) — no I/O, trivially unit-testable.

A quest has an effort of 0 to 2. After a short night, after much exercise, in
the first days after a gap, or when few quests were finished, the app gives no
quest of effort 2. The user can still choose a harder level. The first rule that
applies gives the sentence that the user reads.
"""

from typing import Optional, Sequence

from constants import (
    HARD_EXERCISE_MIN,
    LIGHT_DAY_ATTEMPTS,
    LIGHT_DAY_EFFORT,
    LIGHT_DAY_MIN_DONE,
    MAX_QUEST_EFFORT,
    MIN_NIGHT_MIN,
    SHORT_SLEEP_MIN,
)
from models import DayLimit, Quest


def day_limit(
    sleep_min: Optional[int],
    exercise_yesterday_min: int,
    returning: bool,
    history: Sequence[Quest],
) -> DayLimit:
    """The highest effort for today. ``sleep_min`` is None without sleep data,
    and a night under MIN_NIGHT_MIN counts as no data.
    ``returning`` marks the first days after a gap (rest.is_returning).
    ``history`` holds the past quest rows without the open ones of days off."""
    reason = _reason(sleep_min, exercise_yesterday_min, returning, history)
    return DayLimit(LIGHT_DAY_EFFORT if reason else MAX_QUEST_EFFORT, reason)


def _reason(
    sleep_min: Optional[int],
    exercise_yesterday_min: int,
    returning: bool,
    history: Sequence[Quest],
) -> Optional[str]:
    if sleep_min is not None and MIN_NIGHT_MIN <= sleep_min < SHORT_SLEEP_MIN:
        return f"You slept {_duration(sleep_min)}, so today is light."
    if exercise_yesterday_min >= HARD_EXERCISE_MIN:
        return f"You moved for {_duration(exercise_yesterday_min)} yesterday, so today is light."
    if returning:
        return "Welcome back! Your first days are light."
    if _finishes_few(history):
        return "Small steps today. Which bud first?"
    return None


def _finishes_few(history: Sequence[Quest]) -> bool:
    """Whether few of the newest quests are done. A skipped or replaced quest
    is a choice, not a miss, and a short history proves nothing."""
    attempts = sorted(
        (quest for quest in history if quest.status in ("done", "open")),
        key=lambda quest: (quest.date, quest.id),
        reverse=True,
    )[:LIGHT_DAY_ATTEMPTS]
    done = sum(quest.status == "done" for quest in attempts)
    return len(attempts) == LIGHT_DAY_ATTEMPTS and done < LIGHT_DAY_MIN_DONE


def _duration(minutes: int) -> str:
    """For example "45 min", "5 h" or "5 h 20 min"."""
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} h"] if hours else []
    if rest or not hours:
        parts.append(f"{rest} min")
    return " ".join(parts)
