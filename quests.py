"""Pure daily-quest engine — no I/O, trivially unit-testable (mirrors
rewards.py/streaks.py).

Quests are generated deterministically from ``(user_id, date)`` via SHA-256
ranking (never Python's process-randomized ``hash()``), persisted by
database.py, and detected as done from log-table facts. Status transitions
are validated by the policy helpers here; the API maps denials to 409 and
the persistence layer stamps the source and completion timestamp.
"""

from dataclasses import replace
from datetime import date
from hashlib import sha256
from math import log1p
from typing import AbstractSet, Mapping, Optional, Sequence

from constants import CHOSEN_SOURCE, MAX_QUEST_EFFORT, WALK_QUEST_STEPS
from models import AppSettings, Quest, QuestDetectionFacts, QuestPlan, QuestSpec
from quest_catalogue import (
    CATALOGUE,
    DEFAULT_QUEST_LEVEL,
    MANDATORY_QUEST_KEYS,
    QUEST_LEVELS,
    SPECS,
)

# Every key that can fill the two slots beside mood_checkin: the rotating quests,
# the weekly weigh-in and the recovery quest. The rotation ranks only
# _ROTATING_KEYS.
ROTATION_POOL: frozenset[str] = frozenset(SPECS) - {"mood_checkin"}

RECOVERY_KEY = "recovery_log"
# Any log completes both, so they never share a day.
_RECOVERY_TWIN = "streak_alive"
# Needs steps from the user's phone (health_import.py).
WALK_KEY = "walk_5000"

# One tap each, and right for every day, so the coach does not change them.
COACH_KEEPS: frozenset[str] = frozenset({"mood_checkin", RECOVERY_KEY})

_ROTATING_KEYS: tuple[str, ...] = tuple(
    key for key in SPECS if key not in MANDATORY_QUEST_KEYS
)

# DEFAULT_SETTINGS["reminder_weekday"] (Monday), used when a user's schedule
# is unset. Kept as a typed literal so pyright can verify the comparison.
_DEFAULT_REMINDER_WEEKDAY: int = 0


def _rotation_rank(user_id: int, day: date, key: str) -> bytes:
    """Deterministic per-key rotation rank: the SHA-256 digest of
    ``f"{user_id}:{day}:{key}"``. Unlike Python's ``hash()`` this survives
    process restarts, so a day's assignment never changes between reads."""
    return sha256(f"{user_id}:{day.isoformat()}:{key}".encode()).digest()


def _weighted_rank(
    user_id: int, day: date, key: str, weights: Mapping[str, float]
) -> tuple[float, bytes]:
    """Rank for weighted sampling without replacement: the digest read as a
    uniform number u gives -ln(1 - u) / weight, so a heavier key tends to rank
    first. Equal weights keep the plain digest order."""
    digest = _rotation_rank(user_id, day, key)
    # 53 bits fit a float exactly, so u stays below 1.
    uniform = (int.from_bytes(digest[:8]) >> 11) / 2**53
    return -log1p(-uniform) / weights.get(key, 1.0), digest


def _rotating_keys(
    user_id: int,
    day: date,
    exclude: AbstractSet[str],
    weights: Optional[Mapping[str, float]] = None,
) -> list[str]:
    """The rotating keys in rank order, minus ``exclude``. ``weights``
    (recommend.py; every weight above zero) makes a key more or less likely to
    rank first; None means equal weights."""
    resolved = weights if weights is not None else {}
    return [
        key
        for key in sorted(
            _ROTATING_KEYS,
            key=lambda key: _weighted_rank(user_id, day, key, resolved),
        )
        if key not in exclude
    ]


def is_weigh_in_day(day: date, settings: AppSettings) -> bool:
    """Whether the date's weekday equals the user's resolved reminder_weekday.
    A None schedule falls back to the DEFAULT_SETTINGS Monday."""
    reminder_weekday = (
        settings.reminder_weekday
        if settings.reminder_weekday is not None
        else _DEFAULT_REMINDER_WEEKDAY
    )
    return day.weekday() == reminder_weekday


def _unavailable(assigned: AbstractSet[str], tracks_steps: bool) -> set[str]:
    """The keys the rotation may not add to a day that has ``assigned``."""
    keys = set(assigned)
    if RECOVERY_KEY in assigned:
        keys.add(_RECOVERY_TWIN)
    if not tracks_steps:
        keys.add(WALK_KEY)
    return keys


def _is_varied(key: str, assigned: AbstractSet[str]) -> bool:
    """Whether ``key`` differs from the rotating quests in ``assigned``: a day
    has one quest of each domain, and one quest that needs movement."""
    spec = SPECS[key]
    others = [SPECS[other] for other in assigned if other not in MANDATORY_QUEST_KEYS]
    return not any(
        other.domain == spec.domain or (other.moves and spec.moves) for other in others
    )


def effort_of(key: str, level: str) -> int:
    """The effort of a quest at ``level``. The hardest level of a quest with
    levels is always hard work."""
    if key in QUEST_LEVELS and level == QUEST_LEVELS[key][-1][0]:
        return MAX_QUEST_EFFORT
    return SPECS[key].effort


def keys_to_avoid(effort: int, levels: Mapping[str, str], quiet: bool) -> set[str]:
    """The keys that the app may not give today: those above ``effort`` at the
    level that comes next, and on a quiet day every key that is not quiet. A
    levelled quest is left out instead of made easier, because an easier row
    would lower the level of the next days too."""
    return {
        key
        for key, spec in SPECS.items()
        if effort_of(key, levels.get(key, DEFAULT_QUEST_LEVEL)) > effort
        or (quiet and not spec.quiet)
    }


def selected_keys(
    user_id: int,
    day: date,
    settings: AppSettings,
    weights: Optional[Mapping[str, float]] = None,
    recovering: bool = False,
    tracks_steps: bool = False,
    avoid: AbstractSet[str] = frozenset(),
) -> list[str]:
    """The day's quest keys in assignment order: mood_checkin, then log_weight
    on weigh-in days, then the recovery quest when ``recovering``
    (rest.needs_recovery), then the highest-ranked rotating keys that keep the
    day varied, to reach three. The walk quest takes part only when
    ``tracks_steps``, and no rotating key comes from ``avoid``. Deterministic for the same arguments and never duplicate
    within a day."""
    picks = ["mood_checkin"]
    if is_weigh_in_day(day, settings):
        picks.append("log_weight")
    if recovering:
        picks.append(RECOVERY_KEY)
    rotating = _rotating_keys(
        user_id, day, _unavailable(set(picks), tracks_steps) | avoid, weights
    )
    for key in rotating:
        if len(picks) < 3 and _is_varied(key, set(picks)):
            picks.append(key)
    return picks


def generate_quests(
    user_id: int,
    day: date,
    settings: AppSettings,
    weights: Optional[Mapping[str, float]] = None,
    levels: Optional[Mapping[str, str]] = None,
    recovering: bool = False,
    tracks_steps: bool = False,
    avoid: AbstractSet[str] = frozenset(),
) -> list[Quest]:
    """The day's three quest drafts (status open, source rules) with catalogue
    metadata, in assignment order. ``levels`` gives the level per quest key.
    Persistence is database.py's job."""
    resolved = levels if levels is not None else {}
    return [
        draft_for_key(key, day, resolved.get(key, DEFAULT_QUEST_LEVEL))
        for key in selected_keys(
            user_id, day, settings, weights, recovering, tracks_steps, avoid
        )
    ]


def _level_values(key: str, level: str) -> tuple[int, int]:
    """The (minutes, xp_value) of one level; an unknown level fails loudly."""
    return next(
        (minutes, xp) for name, minutes, xp in QUEST_LEVELS[key] if name == level
    )


def draft_for_key(key: str, day: date, level: str = DEFAULT_QUEST_LEVEL) -> Quest:
    """A single open quest draft for one catalogue key (id 0; the persistence
    layer stamps the real id/created_at). Replacement rows can be any rotating
    key not represented by a row that day — not necessarily one of the day's
    originally selected keys — so the route builds them from this.
    ``level`` matters only for a quest in QUEST_LEVELS."""
    spec = SPECS[key]
    title, description = spec.title, spec.description
    xp_value, difficulty = spec.xp_value, spec.size
    if key in QUEST_LEVELS:
        minutes, xp_value = _level_values(key, level)
        title = f"Move for {minutes} minutes"
        description = f"Log exercise totalling at least {minutes} minutes today."
        difficulty = level
    return Quest(
        id=0,
        date=day.isoformat(),
        quest_key=key,
        domain=spec.domain,
        title=title,
        description=description,
        xp_value=xp_value,
        status="open",
        difficulty=difficulty,
        source="rules",
        created_at="",
    )


def can_replace(
    user_id: int,
    day: date,
    assigned_keys: AbstractSet[str],
    replaced_count: int,
    weights: Optional[Mapping[str, float]] = None,
    tracks_steps: bool = False,
    avoid: AbstractSet[str] = frozenset(),
) -> tuple[bool, Optional[str]]:
    """Whether a replacement is allowed and which key it would use. Denied
    (False, None) when the one-per-day cap is reached or every rotating key is
    in ``avoid`` or already represented by a row that day; otherwise the highest-ranked
    unassigned rotating key, if possible one that keeps the day varied."""
    if replaced_count >= 1:
        return False, None
    ranked = _rotating_keys(
        user_id, day, _unavailable(assigned_keys, tracks_steps) | avoid, weights
    )
    if not ranked:
        return False, None
    varied = [key for key in ranked if _is_varied(key, assigned_keys)]
    return True, (varied or ranked)[0]


def size_of(key: str, level: str) -> tuple[int, int]:
    """The (effort, minutes) of a quest, to compare two quests."""
    minutes = _level_values(key, level)[0] if key in QUEST_LEVELS else SPECS[key].minutes
    return effort_of(key, level), minutes


def easier_level(quest: Quest) -> Optional[Quest]:
    """A draft of ``quest`` one level lower, or None."""
    names = [name for name, _, _ in QUEST_LEVELS.get(quest.quest_key, ())]
    position = names.index(quest.difficulty) if quest.difficulty in names else 0
    if position == 0:
        return None
    return draft_for_key(
        quest.quest_key, date.fromisoformat(quest.date), names[position - 1]
    )


def swap_choices(
    user_id: int, day: date, rows: Sequence[Quest], plan: QuestPlan, replaced_count: int
) -> dict[int, list[str]]:
    """For each open quest that the coach may change, the keys that may replace
    it, best first. None has levels, so its title is known now. No key needs
    more effort than the quest that leaves, and if possible the day stays
    varied. The lists are empty after the one replacement of the day."""
    used = {quest.quest_key for quest in rows}
    ranked = _rotating_keys(
        user_id, day, _unavailable(used, plan.tracks_steps) | plan.avoid, plan.weights
    )
    choices: dict[int, list[str]] = {}
    for quest in rows:
        if quest.status != "open" or quest.quest_key in COACH_KEEPS:
            continue
        kept = {q.quest_key for q in rows if q.status != "replaced" and q.id != quest.id}
        effort = effort_of(quest.quest_key, quest.difficulty)
        allowed = [
            key
            for key in ranked
            if key not in QUEST_LEVELS and SPECS[key].effort <= effort
        ]
        varied = [key for key in allowed if _is_varied(key, kept)]
        choices[quest.id] = [] if replaced_count else varied or allowed
    return choices


def too_hard(rows: Sequence[Quest], effort: int) -> list[Quest]:
    """The open quests above ``effort``, without one whose level the user chose."""
    return [
        quest
        for quest in rows
        if quest.status == "open"
        and quest.source != CHOSEN_SOURCE
        and effort_of(quest.quest_key, quest.difficulty) > effort
    ]


def not_quiet(rows: Sequence[Quest]) -> list[Quest]:
    """The open quests that do not fit a quiet day."""
    return [
        quest
        for quest in rows
        if quest.status == "open" and not SPECS[quest.quest_key].quiet
    ]


def plan_swaps(
    user_id: int,
    day: date,
    rows: Sequence[Quest],
    leaving: Sequence[Quest],
    plan: QuestPlan,
    source: str,
) -> list[tuple[int, Quest]]:
    """A new draft for each quest in ``leaving``, as (id of the old row, draft).
    ``rows`` are all rows of the day. The new quests are not in ``plan.avoid``
    and, if possible, keep the day varied. ``source`` marks the drafts."""
    used = {quest.quest_key for quest in rows}
    left = {quest.id for quest in leaving}
    kept = {q.quest_key for q in rows if q.status != "replaced" and q.id not in left}
    swaps: list[tuple[int, Quest]] = []
    for quest in leaving:
        ranked = _rotating_keys(
            user_id, day, _unavailable(used, plan.tracks_steps) | plan.avoid, plan.weights
        )
        if not ranked:
            break
        key = next((key for key in ranked if _is_varied(key, kept)), ranked[0])
        used.add(key)
        kept.add(key)
        draft = draft_for_key(key, day, plan.levels.get(key, DEFAULT_QUEST_LEVEL))
        swaps.append((quest.id, replace(draft, source=source)))
    return swaps


def _with_status(
    quest: Quest, status: str, source: str, completed_at: Optional[str]
) -> Quest:
    """A copy of ``quest`` with the new status fields. ``source`` is passed
    through so reconcile can stamp 'detected' while manual transitions keep
    the row's original source until the persistence layer stamps it."""
    return Quest(
        id=quest.id,
        date=quest.date,
        quest_key=quest.quest_key,
        domain=quest.domain,
        title=quest.title,
        description=quest.description,
        xp_value=quest.xp_value,
        status=status,
        difficulty=quest.difficulty,
        source=source,
        created_at=quest.created_at,
        completed_at=completed_at,
    )


def mark_done(quest: Quest, now: str) -> Quest:
    """Idempotent completion: an open quest becomes done with ``now`` as its
    completed_at; an already-done quest is returned unchanged."""
    if quest.status == "done":
        return quest
    return _with_status(quest, "done", quest.source, now)


def mark_skipped(quest: Quest) -> Quest:
    """Terminal skip, zero XP: an open quest becomes skipped with no
    completion timestamp; an already-skipped quest is returned unchanged."""
    if quest.status == "skipped":
        return quest
    return _with_status(quest, "skipped", quest.source, None)


def mark_replaced(quest: Quest) -> Quest:
    """Mark a quest replaced (terminal, no longer current, no XP); the
    replacement row is created separately by the persistence layer."""
    if quest.status == "replaced":
        return quest
    return _with_status(quest, "replaced", quest.source, None)


def is_terminal(quest: Quest) -> bool:
    """Skipped and replaced quests are terminal — they can never become
    current again (done stays idempotently re-completable, so it is not
    terminal)."""
    return quest.status in ("skipped", "replaced")


def completion_allowed(quest: Quest) -> bool:
    """Open quests complete; done quests complete idempotently (200 no-op);
    skipped/replaced quests are 409."""
    return quest.status in ("open", "done")


def skip_allowed(quest: Quest) -> bool:
    """Open quests skip; skipped quests skip idempotently; done/replaced
    quests are 409."""
    return quest.status in ("open", "skipped")


def _entry_proves(spec: QuestSpec, facts: QuestDetectionFacts) -> bool:
    """Whether the day has the entry that the catalogue row names."""
    if spec.exercise_types:
        logged = sum(facts.exercise_by_type.get(t, 0) for t in spec.exercise_types)
        return logged >= spec.minutes
    return spec.habit in facts.habits


def detect(
    facts: QuestDetectionFacts, exercise_level: str = DEFAULT_QUEST_LEVEL
) -> set[str]:
    """The quest keys whose completion the given facts prove. A catalogue row
    can name its own entry (QuestSpec.habit, QuestSpec.exercise_types). The
    first quests map to a fact here: weight row, exercise sum at the minutes of
    ``exercise_level``, meal row, mood row, any habit row, step total, or any
    entry row (streak_alive and recovery_log). No fact proves the other quests,
    so the user completes them by hand."""
    detected = {spec.key for spec in CATALOGUE if _entry_proves(spec, facts)}
    if facts.has_weight:
        detected.add("log_weight")
    if facts.exercise_min >= _level_values("exercise_10", exercise_level)[0]:
        detected.add("exercise_10")
    if facts.has_meal:
        detected.add("log_meal")
    if facts.has_mood:
        detected.add("mood_checkin")
    if facts.has_habit:
        detected.add("habit_checkin")
    if facts.steps >= WALK_QUEST_STEPS:
        detected.add(WALK_KEY)
    if facts.has_any_entry:
        detected.update((_RECOVERY_TWIN, RECOVERY_KEY))
    return detected


def reconcile(quests: Sequence[Quest], facts: QuestDetectionFacts) -> list[Quest]:
    """Return quest copies with open quests whose key the facts detect marked
    done (source 'detected'; the completion timestamp is stamped by the
    persistence layer). A levelled quest needs the minutes of its own level.
    Every other quest passes through untouched."""
    updated: list[Quest] = []
    for quest in quests:
        level = (
            quest.difficulty
            if quest.quest_key in QUEST_LEVELS
            else DEFAULT_QUEST_LEVEL
        )
        if quest.status == "open" and quest.quest_key in detect(facts, level):
            updated.append(_with_status(quest, "done", "detected", None))
        else:
            updated.append(quest)
    return updated
