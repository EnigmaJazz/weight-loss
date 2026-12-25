"""Pure personal-records engine — no I/O, trivially unit-testable (mirrors
streaks.py/weekly.py).

Records are derived on read and never persisted. There is no sleep or weight
record on purpose: those would reward too much sleep or fast weight loss.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import AbstractSet, Iterable, Optional, Sequence

from models import (
    ActiveWeek,
    DayTotal,
    ExerciseEntry,
    MomentumDayFacts,
    PersonalRecord,
)
from momentum import action_count
from weekly import week_start

CONSISTENCY_WEEKS = 4  # the current week and the three before it
MIN_STREAK_DAYS = 2  # one day is not a streak


def active_days(facts: Sequence[MomentumDayFacts], today: date) -> set[date]:
    """The days up to ``today`` with at least one log or done quest."""
    days = {date.fromisoformat(f.date) for f in facts if action_count(f) > 0}
    return {day for day in days if day <= today}


def active_weeks(days: AbstractSet[date], today: date) -> list[ActiveWeek]:
    """Active days in each of the last weeks, newest week first."""
    weeks: list[ActiveWeek] = []
    for back in range(CONSISTENCY_WEEKS):
        monday = week_start(today) - timedelta(weeks=back)
        count = sum(monday <= day < monday + timedelta(days=7) for day in days)
        weeks.append(ActiveWeek(week_start=monday.isoformat(), active_days=count))
    return weeks


def longest_streak(
    days: AbstractSet[date], rest_days: AbstractSet[str]
) -> Optional[PersonalRecord]:
    """The longest run of active days, dated by its first day. A rest day
    without activity neither adds to the run nor ends it."""
    runs: list[tuple[str, int]] = []
    previous: Optional[date] = None
    for day in sorted(days):
        if previous is not None and all(
            (previous + timedelta(days=offset)).isoformat() in rest_days
            for offset in range(1, (day - previous).days)
        ):
            start, length = runs[-1]
            runs[-1] = (start, length + 1)
        else:
            runs.append((day.isoformat(), 1))
        previous = day
    best = _best("longest_streak", runs)
    return best if best and best.value >= MIN_STREAK_DAYS else None


def current_streak(
    days: AbstractSet[date], rest_days: AbstractSet[str], today: date
) -> int:
    """The active days in the run that reaches today. A day in progress does
    not end the run, and a rest day follows the same rule as above."""
    count = 0
    day = today
    first = min(days, default=today)
    while day >= first:
        if day in days:
            count += 1
        elif day != today and day.isoformat() not in rest_days:
            break
        day -= timedelta(days=1)
    return count


def _best(key: str, values: Iterable[tuple[str, int]]) -> Optional[PersonalRecord]:
    """The highest value; the earliest date keeps a tie."""
    ordered = sorted(values, key=lambda item: (-item[1], item[0]))
    if not ordered or ordered[0][1] <= 0:
        return None
    return PersonalRecord(key=key, value=ordered[0][1], date=ordered[0][0])


def personal_records(
    steps: Sequence[DayTotal],
    exercise: Sequence[ExerciseEntry],
    days: AbstractSet[date],
    rest_days: AbstractSet[str],
    today: date,
) -> list[PersonalRecord]:
    """The records that have data, in display order. A week is dated by its
    Monday. Entries after ``today`` do not count."""
    limit = today.isoformat()
    past = [entry for entry in exercise if entry.date <= limit]
    weeks: dict[str, int] = defaultdict(int)
    for entry in past:
        weeks[week_start(date.fromisoformat(entry.date)).isoformat()] += (
            entry.duration_min
        )
    found = (
        _best("most_steps", ((d.date, d.value) for d in steps if d.date <= limit)),
        _best("longest_workout", ((e.date, e.duration_min) for e in past)),
        _best("best_exercise_week", weeks.items()),
        longest_streak(days, rest_days),
    )
    return [record for record in found if record is not None]
