"""Pure momentum engine — no I/O, trivially unit-testable (mirrors
rewards.py/streaks.py/xp.py).

Momentum classifies each local calendar date into an engagement tier from
per-date facts (done quests, current assignments, log rows) and derives the
trailing 21-day successful-day window. A planned rest day never lowers it: the
window skips the day and reaches one day further back, unless the day was
successful anyway. Everything derives from the quest, log and rest tables on read; nothing is ever persisted.
"""

from datetime import date, timedelta
from typing import AbstractSet, Sequence

from models import (
    AchievementFacts,
    DailyPlant,
    MomentumDayFacts,
    MomentumState,
    PlantQuest,
)

# The trailing window: today minus 20 days through today (inclusive).
WINDOW_DAYS = 21

# Tier display values per the momentum spec.
TIER_NONE = "none"
TIER_SPARK = "Spark"
TIER_GOOD = "Good Day"
TIER_GREAT = "Great Day"
TIER_REST = "Rest Day"  # a planned rest day that was not successful

_SUCCESSFUL_TIERS: frozenset[str] = frozenset({TIER_GOOD, TIER_GREAT})


def action_count(facts: MomentumDayFacts) -> int:
    """Total actions for one date: done quests plus the user's log rows
    (weight/exercise/meal/mood/habit). Each quest and row counts once (row
    count, not distinct dates); database.py gathers the mood/habit rows."""
    return facts.done_quests + facts.log_rows


def classify_day(facts: MomentumDayFacts) -> str:
    """The engagement tier for one date per the momentum spec:

    - no current assignment (all rows replaced) -> ``none``, regardless of logs;
    - every current assignment done and at least one action -> ``Great Day``
      (takes precedence over the lower tiers);
    - at least two actions -> ``Good Day``;
    - at least one action -> ``Spark``;
    - otherwise -> ``none``.

    A skipped quest is assigned but not done, so it blocks Great Day; done
    quests count as actions, so a fully-done day is Great even with no logs.
    """
    if facts.assigned_quests == 0:
        return TIER_NONE
    actions = action_count(facts)
    if actions >= 1 and facts.done_quests == facts.assigned_quests:
        return TIER_GREAT
    if actions >= 2:
        return TIER_GOOD
    if actions >= 1:
        return TIER_SPARK
    return TIER_NONE


def is_successful(tier: str) -> bool:
    """Good Day and Great Day are successful; Spark and none are not."""
    return tier in _SUCCESSFUL_TIERS


def daily_plants(facts: AchievementFacts, spots: int) -> list[DailyPlant]:
    """The plants of the newest ``spots`` Great Days, oldest first. Great Days
    take the spots in turn, so a new plant replaces only the oldest one."""
    quests: dict[str, list[PlantQuest]] = {}
    for quest in facts.done_quests:
        quests.setdefault(quest.date, []).append(PlantQuest(quest.domain, quest.title))
    days = [day.date for day in facts.momentum_days if classify_day(day) == TIER_GREAT]
    plants = [
        DailyPlant(day, index % spots, quests[day])
        for index, day in enumerate(sorted(days))
    ]
    return plants[-spots:]


def window_start(today: date, rest_days: AbstractSet[str]) -> date:
    """The earliest date the window can reach when it skips every rest day."""
    day = today
    remaining = WINDOW_DAYS
    while True:
        if day.isoformat() not in rest_days:
            remaining -= 1
            if remaining == 0:
                return day
        day -= timedelta(days=1)


def momentum_state(
    facts: Sequence[MomentumDayFacts],
    today: date,
    rest_days: AbstractSet[str] = frozenset(),
) -> MomentumState:
    """Derive the full momentum response from one user's per-date facts.

    Only the newest 21 dates ending ``today`` (inclusive) contribute, without
    the rest days that were not successful; window dates without facts resolve to ``none`` (no quests
    assigned that day). ``successful_days`` recounts Good/Great days from the
    window dates, so days outside the window never count.
    """
    by_date = {fact.date: fact for fact in facts}
    tiers: list[str] = []
    today_tier = TIER_REST
    day = today
    while len(tiers) < WINDOW_DAYS:
        day_str = day.isoformat()
        tier = classify_day(by_date.get(day_str, MomentumDayFacts(date=day_str)))
        if day_str not in rest_days or is_successful(tier):
            tiers.append(tier)
            if day == today:
                today_tier = tier
        day -= timedelta(days=1)
    return MomentumState(
        today_tier=today_tier,
        successful_days=sum(1 for tier in tiers if is_successful(tier)),
        window_days=WINDOW_DAYS,
        is_successful_today=is_successful(today_tier),
    )
