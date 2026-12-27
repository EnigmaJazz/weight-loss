"""The valley (R7): five places that grow from finished quests."""

from datetime import date, timedelta

import pytest

import quests
import valley
from quest_catalogue import CATALOGUE


def _by_key(done: dict[str, int]) -> dict[str, tuple[int, int, int | None]]:
    return {place.key: (place.done, place.level, place.next_at) for place in valley.places(done)}


def test_every_quest_builds_one_place_and_the_weigh_in_builds_none():
    """S1, S2: a new domain in the catalogue must get a place."""
    built = [domain for place in valley.PLACES for domain in place.domains]
    assert len(built) == len(set(built))
    assert set(built) == {spec.domain for spec in CATALOGUE} - {"weight"}


@pytest.mark.parametrize(
    ("done", "level", "next_at"),
    [(0, 0, 3), (2, 0, 3), (3, 1, 10), (9, 1, 10), (10, 2, 25), (25, 3, 50), (49, 3, 50), (50, 4, None), (900, 4, None)],
)
def test_levels(done, level, next_at):
    assert _by_key({"nutrition": done})["garden"] == (done, level, next_at)


def test_a_place_adds_the_quests_of_its_areas_and_ignores_the_others():
    done = {"movement": 2, "exercise": 1, "strength": 1, "weight": 40, "old_area": 9}
    assert _by_key(done) == {
        "lookout": (4, 1, 10),
        "garden": (0, 0, 3),
        "cabin": (0, 0, 3),
        "pond": (0, 0, 3),
        "harbour": (0, 0, 3),
    }


@pytest.mark.asyncio
async def test_the_valley_counts_only_the_users_own_finished_quests(app, client, pair):
    """S1, S8: quests from earlier days count. Skipped and open quests do not."""
    assert (await client.get("/api/valley")).status_code == 401
    alice, bob = pair
    db = app.state.db
    alice_id = db.get_user_by_username("alice").id
    key = next(spec.key for spec in CATALOGUE if spec.domain == "nutrition")
    for back, status in enumerate(("done", "done", "done", "skipped", "open")):
        day = date.today() - timedelta(days=back * 30)
        [row] = db.insert_quests(alice_id, day.isoformat(), [quests.draft_for_key(key, day)])
        if status != "open":
            db.update_quest_status(alice_id, row.id, status)
    places = (await alice.get("/api/valley")).json()["places"]
    assert places[1] == {
        "key": "garden", "name": "Kitchen garden", "domains": ["nutrition"], "done": 3, "level": 1, "next_at": 10,
    }
    assert [place["done"] for place in places] == [0, 3, 0, 0, 0]
    assert {place["done"] for place in (await bob.get("/api/valley")).json()["places"]} == {0}
