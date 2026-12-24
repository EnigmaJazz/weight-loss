"""Pure rules-based quest scoring (R3) — no I/O, trivially unit-testable.

Each rotating quest gets a weight: relevance x preference x difficulty fit x
novelty (docs/strategy.md, RELEASE 3). quests.py samples the day's rotating
quests by that weight, so a low score makes a quest less likely but never
removes it. With no goals and no history every weight is 1.0.

A quest with levels also gets the level that fits the user's recent results.
"""

from datetime import date, timedelta
from itertools import takewhile
from typing import Sequence

from constants import (
    DEFAULT_QUEST_LEVEL,
    DOMAIN_QUESTS,
    GOAL_QUESTS,
    MANDATORY_QUEST_KEYS,
    QUEST_LEVELS,
    QUEST_POOL,
    RECOMMEND_FAILURE_RUN,
    RECOMMEND_LOW_FACTOR,
    RECOMMEND_MIN_COMPLETION_RATE,
    RECOMMEND_RATE_ATTEMPTS,
    RECOMMEND_REJECTIONS,
    RECOMMEND_RELEVANCE_STEP,
    RECOMMEND_REPEAT_FACTOR,
    RECOMMEND_SUCCESS_RUN,
)
from models import AppSettings, Quest


def rotation_weights(
    day: date, settings: AppSettings, history: Sequence[Quest]
) -> dict[str, float]:
    """The weight of every rotating quest key for ``day``. ``history`` holds
    the user's quest rows from the days before ``day``, in any order."""
    newest_first = _newest_first(history)
    weights: dict[str, float] = {}
    for key, domain, *_ in QUEST_POOL:
        if key in MANDATORY_QUEST_KEYS:
            continue
        weights[key] = (
            _relevance(key, settings)
            * _preference(domain, newest_first)
            * _difficulty_fit(key, newest_first)
            * _novelty(key, day, newest_first)
        )
    return weights


def quest_levels(history: Sequence[Quest]) -> dict[str, str]:
    """The level to assign next for every quest that has levels. ``history``
    is the same as for rotation_weights."""
    newest_first = _newest_first(history)
    return {key: _next_level(key, newest_first) for key in QUEST_LEVELS}


def _newest_first(history: Sequence[Quest]) -> list[Quest]:
    return sorted(history, key=lambda quest: quest.date, reverse=True)


def _attempts(key: str, newest_first: Sequence[Quest]) -> list[Quest]:
    """Past rows that ended done or were left open. A skipped or replaced row
    counts as preference, not as an attempt."""
    return [
        quest
        for quest in newest_first
        if quest.quest_key == key and quest.status in ("done", "open")
    ]


def _next_level(key: str, newest_first: Sequence[Quest]) -> str:
    """The level of the newest attempt, moved one step when the attempts at
    that level form a run: easier after misses, harder after completions. A
    level the user picked is on the row, so it carries over."""
    attempts = _attempts(key, newest_first)
    if not attempts:
        return DEFAULT_QUEST_LEVEL
    level = attempts[0].difficulty
    done = [
        quest.status == "done"
        for quest in takewhile(lambda quest: quest.difficulty == level, attempts)
    ]
    names = [name for name, _, _ in QUEST_LEVELS[key]]
    position = names.index(level)
    if len(done) >= RECOMMEND_FAILURE_RUN and not any(done[:RECOMMEND_FAILURE_RUN]):
        position = max(position - 1, 0)
    elif len(done) >= RECOMMEND_SUCCESS_RUN and all(done[:RECOMMEND_SUCCESS_RUN]):
        position = min(position + 1, len(names) - 1)
    return names[position]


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


def _difficulty_fit(key: str, newest_first: Sequence[Quest]) -> float:
    """Lower for a quest the user keeps missing at the level they would get
    next. A step to an easier level therefore starts again at 1.0. A quest
    without levels has nothing easier to offer, so it keeps 1.0."""
    if key not in QUEST_LEVELS:
        return 1.0
    level = _next_level(key, newest_first)
    done = [
        quest.status == "done"
        for quest in _attempts(key, newest_first)
        if quest.difficulty == level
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
