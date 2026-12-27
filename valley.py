"""The valley (R7), pure — no I/O. Five places that grow from finished quests.

Only the number of finished quests counts. Minutes, steps, calories and weight
never count, so more exercise in one day does not build faster, and the weigh-in
quest builds nothing. A place never shrinks, because a finished quest stays.
"""

from typing import Mapping

from models import ValleyPlace, ValleySpec

# The drawings are in static/index.html (#valley), one group for each key.
PLACES: tuple[ValleySpec, ...] = (
    ValleySpec("lookout", "Lookout", ("movement", "exercise", "strength")),
    ValleySpec("garden", "Kitchen garden", ("nutrition",)),
    ValleySpec("cabin", "Cabin", ("sleep", "recovery")),
    ValleySpec("pond", "Pond", ("wellbeing",)),
    ValleySpec("harbour", "Harbour", ("routine",)),
)

# The finished quests that start each level.
LEVELS: tuple[int, ...] = (3, 10, 25, 50)


def places(done: Mapping[str, int]) -> list[ValleyPlace]:
    """Every place, from the number of finished quests in each domain."""
    result: list[ValleyPlace] = []
    for spec in PLACES:
        count = sum(done.get(domain, 0) for domain in spec.domains)
        level = sum(count >= least for least in LEVELS)
        next_at = LEVELS[level] if level < len(LEVELS) else None
        result.append(ValleyPlace(spec.key, spec.name, spec.domains, count, level, next_at))
    return result
