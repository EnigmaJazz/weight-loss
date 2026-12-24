"""Pure rules-based quest scoring (R3) — no I/O, trivially unit-testable.

Each rotating quest gets a weight: relevance x preference x difficulty fit x
novelty (docs/strategy.md, RELEASE 3). quests.py samples the day's rotating
quests by that weight, so a low score makes a quest less likely but never
removes it. With no goals and no history every weight is 1.0.
"""

from datetime import date, timedelta
from typing import Sequence

from constants import (
    DOMAIN_QUESTS,
    GOAL_QUESTS,
    MANDATORY_QUEST_KEYS,
    QUEST_POOL,
    RECOMMEND_FAILURE_RUN,
    RECOMMEND_LOW_FACTOR,
    RECOMMEND_MIN_COMPLETION_RATE,
    RECOMMEND_RATE_ATTEMPTS,
    RECOMMEND_REJECTIONS,
    RECOMMEND_RELEVANCE_STEP,
    RECOMMEND_REPEAT_FACTOR,
)
from models import AppSettings, Quest


def rotation_weights(
    day: date, settings: AppSettings, history: Sequence[Quest]
) -> dict[str, float]:
    """The weight of every rotating quest key for ``day``. ``history`` holds
    the user's quest rows from the days before ``day``, in any order."""
    newest_first = sorted(history, key=lambda quest: quest.date, reverse=True)
    weights: dict[str, float] = {}
    for key, domain, _, _, _, size in QUEST_POOL:
        if key in MANDATORY_QUEST_KEYS:
            continue
        weights[key] = (
            _relevance(key, settings)
            * _preference(domain, newest_first)
            * _difficulty_fit(key, size, newest_first)
            * _novelty(key, day, newest_first)
        )
    return weights


def _relevance(key: str, settings: AppSettings) -> float:
    """One step up when a primary or secondary goal matches the quest, and one
    more when a chosen health domain does. Unknown values match nothing."""
    goals = [settings.primary_goal or "", *settings.secondary_goals]
    by_goal = any(key in GOAL_QUESTS.get(goal, ()) for goal in goals)
    by_domain = any(
        key in DOMAIN_QUESTS.get(domain, ()) for domain in settings.health_domains
    )
    return 1.0 + RECOMMEND_RELEVANCE_STEP * (int(by_goal) + int(by_domain))


def _preference(domain: str, history: Sequence[Quest]) -> float:
    """Lower once the user skipped or replaced quests of this domain often."""
    rejections = sum(
        quest.domain == domain and quest.status in ("skipped", "replaced")
        for quest in history
    )
    return RECOMMEND_LOW_FACTOR if rejections >= RECOMMEND_REJECTIONS else 1.0


def _difficulty_fit(key: str, size: str, newest_first: Sequence[Quest]) -> float:
    """Lower for a harder quest the user keeps missing. An attempt is a past
    row that ended done or was left open; rejections count as preference, not
    as failure. Small quests have no easier level, so they keep 1.0."""
    if size == "small":
        return 1.0
    done = [
        quest.status == "done"
        for quest in newest_first
        if quest.quest_key == key and quest.status in ("done", "open")
    ]
    run = done[:RECOMMEND_FAILURE_RUN]
    recent = done[:RECOMMEND_RATE_ATTEMPTS]
    failure_run = len(run) == RECOMMEND_FAILURE_RUN and not any(run)
    low_rate = (
        len(recent) == RECOMMEND_RATE_ATTEMPTS
        and sum(recent) / len(recent) < RECOMMEND_MIN_COMPLETION_RATE
    )
    return RECOMMEND_LOW_FACTOR if failure_run or low_rate else 1.0


def _novelty(key: str, day: date, history: Sequence[Quest]) -> float:
    """Lower for a quest that was already assigned the day before."""
    yesterday = (day - timedelta(days=1)).isoformat()
    repeated = any(
        quest.quest_key == key and quest.date == yesterday for quest in history
    )
    return RECOMMEND_REPEAT_FACTOR if repeated else 1.0
