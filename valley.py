"""The valley (R7), pure — no I/O. Five places that grow from finished quests.

Only the number of finished quests counts. Minutes, steps, calories and weight
never count, so more exercise in one day does not build faster, and the weigh-in
quest builds nothing. A place never shrinks, because a finished quest stays.

Now and then an animal visits a place, on a day with a finished quest. One quest
is enough: more quests on a day do not make a visit more likely.
"""

from datetime import date
from hashlib import sha256
from typing import Mapping, Optional, Sequence

from models import ValleyAnimal, ValleyPlace, ValleySpec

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

# The drawings are in static/index.html, one symbol "animal-<key>" for each key.
ANIMALS: tuple[ValleyAnimal, ...] = (
    ValleyAnimal("hare", "Hare", "lookout"),
    ValleyAnimal("kestrel", "Kestrel", "lookout"),
    ValleyAnimal("robin", "Robin", "garden"),
    ValleyAnimal("hedgehog", "Hedgehog", "garden"),
    ValleyAnimal("squirrel", "Squirrel", "cabin"),
    ValleyAnimal("owl", "Owl", "cabin"),
    ValleyAnimal("frog", "Frog", "pond"),
    ValleyAnimal("duck", "Duck", "pond"),
    ValleyAnimal("puffin", "Puffin", "harbour"),
    ValleyAnimal("seal", "Seal", "harbour"),
    ValleyAnimal("deer", "Deer", "lookout", 2),
    ValleyAnimal("butterfly", "Butterfly", "garden", 2),
    ValleyAnimal("badger", "Badger", "cabin", 2),
    ValleyAnimal("otter", "Otter", "pond", 2),
    ValleyAnimal("crab", "Crab", "harbour", 2),
    ValleyAnimal("sheep", "Sheep", "lookout", 3),
    ValleyAnimal("snail", "Snail", "garden", 3),
    ValleyAnimal("bat", "Bat", "cabin", 3),
    ValleyAnimal("swan", "Swan", "pond", 3),
    ValleyAnimal("octopus", "Octopus", "harbour", 3),
)

VISIT_LEVEL = 2  # a place gets visitors from this level
VISIT_ODDS = 4  # a visit on one of this many days with a finished quest


def places(done: Mapping[str, int]) -> list[ValleyPlace]:
    """Every place, from the number of finished quests in each domain."""
    result: list[ValleyPlace] = []
    for spec in PLACES:
        count = sum(done.get(domain, 0) for domain in spec.domains)
        level = sum(count >= least for least in LEVELS)
        next_at = LEVELS[level] if level < len(LEVELS) else None
        result.append(ValleyPlace(spec.key, spec.name, spec.domains, count, level, next_at))
    return result


def last_place(last: Mapping[str, str]) -> Optional[str]:
    """The key of the place that the newest finished quest builds. ``last`` holds
    the time of the last finished quest in each domain."""
    built = {spec.key: max((last.get(domain, "") for domain in spec.domains)) for spec in PLACES}
    newest = max(built, key=lambda key: built[key])
    return newest if built[newest] else None


def finished_on(last: Mapping[str, str], day: date) -> bool:
    """True if a quest that builds a place was finished on this day. ``last`` is
    the same as in last_place."""
    return any(last.get(domain, "").startswith(day.isoformat()) for spec in PLACES for domain in spec.domains)


def animals(batch: int) -> tuple[ValleyAnimal, ...]:
    """The animals of the released batches."""
    return tuple(animal for animal in ANIMALS if animal.batch <= batch)


def visitor(
    user_id: int, day: date, built: list[ValleyPlace], seen: Mapping[str, str], released: Sequence[ValleyAnimal]
) -> Optional[ValleyAnimal]:
    """The animal that visits on a day with a finished quest, or None. ``seen``
    holds the day of the first visit of each animal in the album.

    The user and the day decide, so the answer is the same each time the app
    asks. An animal that is not in the album comes first, and it can come on any
    later day, so the user cannot miss one for ever."""
    today = next((animal for animal in released if seen.get(animal.key) == day.isoformat()), None)
    if today is not None:
        return today
    if _draw(user_id, day, "visit") % VISIT_ODDS:
        return None
    ready = {place.key for place in built if place.level >= VISIT_LEVEL}
    guests = [animal for animal in released if animal.place in ready]
    choices = [animal for animal in guests if animal.key not in seen] or guests
    return choices[_draw(user_id, day, "animal") % len(choices)] if choices else None


def _draw(user_id: int, day: date, what: str) -> int:
    """A number by chance that is fixed for one user, day and question."""
    return int.from_bytes(sha256(f"{what}:{user_id}:{day.isoformat()}".encode()).digest()[:8])
