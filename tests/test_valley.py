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


def test_the_fox_goes_to_the_place_of_the_last_finished_quest():
    """S6: the weigh-in builds no place, so it never moves the fox."""
    last = {"nutrition": "2026-12-26T10:00:00", "sleep": "2026-12-27T07:00:00", "weight": "2026-12-27T08:00:00"}
    assert valley.last_place(last) == "cabin"
    assert valley.last_place({"weight": "2026-12-27T08:00:00"}) is None


FIRST = valley.animals(1)
DAYS = [date(2027, 1, 1) + timedelta(days=n) for n in range(400)]


def test_each_place_has_visitors():
    for batch in {animal.batch for animal in valley.ANIMALS}:
        assert {a.place for a in valley.ANIMALS if a.batch == batch} == {spec.key for spec in valley.PLACES}
    assert len({animal.key for animal in valley.ANIMALS}) == len(valley.ANIMALS)


def test_only_a_place_at_level_two_gets_a_visitor():
    """S7: level 1 is not enough."""
    built = valley.places({"wellbeing": 10, "nutrition": 9})
    guests = {animal.place for day in DAYS if (animal := valley.visitor(1, day, built, {}, FIRST))}
    assert guests == {"pond"}
    assert all(valley.visitor(1, day, valley.places({"wellbeing": 9}), {}, FIRST) is None for day in DAYS)


def test_a_visit_is_rare_and_does_not_change_during_the_day():
    built = valley.places({"wellbeing": 10})
    visits = [day for day in DAYS if valley.visitor(1, day, built, {}, FIRST)]
    assert 70 <= len(visits) <= 130  # about one day in four
    assert visits == [day for day in DAYS if valley.visitor(1, day, built, {}, FIRST)]
    assert visits != [day for day in DAYS if valley.visitor(2, day, built, {}, FIRST)]


def test_more_quests_on_a_day_do_not_bring_more_visits():
    few, many = valley.places({"wellbeing": 10}), valley.places({"wellbeing": 24})
    assert [valley.visitor(1, day, few, {}, FIRST) for day in DAYS] == [valley.visitor(1, day, many, {}, FIRST) for day in DAYS]


def test_every_animal_comes_and_a_new_one_comes_first():
    """S7: nobody can miss an animal for ever."""
    built = valley.places(dict.fromkeys(("movement", "nutrition", "sleep", "wellbeing", "routine"), 10))
    seen: dict[str, str] = {}
    visits = 0
    for day in DAYS:
        animal = valley.visitor(1, day, built, seen, FIRST)
        if animal and len(seen) < len(FIRST):
            assert animal.key not in seen
            seen[animal.key] = day.isoformat()
            visits += 1
    assert visits == len(FIRST)
    assert any(valley.visitor(1, day, built, seen, FIRST) for day in DAYS[-60:])  # a full album still gets visits


def test_a_new_batch_comes_before_the_animals_in_a_full_album():
    built = valley.places(dict.fromkeys(("movement", "nutrition", "sleep", "wellbeing", "routine"), 10))
    seen = dict.fromkeys((animal.key for animal in FIRST), "2026-12-31")
    batches = {animal.batch for day in DAYS if (animal := valley.visitor(1, day, built, seen, valley.animals(2)))}
    assert batches == {2}


def test_the_new_animal_of_today_stays_all_day():
    """A place that reaches level 2 later in the day does not send it away."""
    day = next(day for day in DAYS if valley.visitor(1, day, valley.places({"wellbeing": 10}), {}, FIRST))
    more = valley.places({"wellbeing": 10, "nutrition": 10, "routine": 10})
    animal = valley.visitor(1, day, more, {"duck": day.isoformat()}, FIRST)
    assert animal is not None and animal.key == "duck"


def test_the_weigh_in_brings_no_visitor():
    today = date(2027, 1, 5)
    assert valley.finished_on({"sleep": "2027-01-05 07:00:00"}, today)
    assert not valley.finished_on({"sleep": "2027-01-04 23:00:00", "weight": "2027-01-05 07:00:00"}, today)


@pytest.mark.asyncio
async def test_a_visitor_goes_in_the_users_own_album(app, pair, monkeypatch):
    monkeypatch.setattr(valley, "VISIT_ODDS", 1)  # a visit on each day with a finished quest
    alice, bob = pair
    db = app.state.db
    alice_id = db.get_user_by_username("alice").id
    key = next(spec.key for spec in CATALOGUE if spec.domain == "wellbeing")

    def finish(day: date) -> None:
        [row] = db.insert_quests(alice_id, day.isoformat(), [quests.draft_for_key(key, day)])
        db.update_quest_status(alice_id, row.id, "done")

    for back in range(1, 11):
        finish(date.today() - timedelta(days=back))
    db.conn.execute("UPDATE quests SET completed_at = date || ' 09:00:00'")
    db.conn.commit()
    data = (await alice.get("/api/valley")).json()
    assert data["places"][3]["level"] == 2
    assert data["visitor"] is None  # no finished quest today
    assert {animal["seen_on"] for animal in data["album"]} == {None}

    finish(date.today())
    data = (await alice.get("/api/valley")).json()
    assert data["visitor"] in ("frog", "duck")
    assert len(data["album"]) == len(FIRST)  # the later batches are a secret
    [met] = [animal for animal in data["album"] if animal["seen_on"]]
    assert (met["key"], met["place"], met["seen_on"]) == (data["visitor"], "pond", date.today().isoformat())
    assert (await alice.get("/api/valley")).json() == data  # one new animal a day
    data = (await bob.get("/api/valley")).json()
    assert data["visitor"] is None
    assert {animal["seen_on"] for animal in data["album"]} == {None}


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
    data = (await alice.get("/api/valley")).json()
    places = data["places"]
    assert data["last"] == "garden"
    assert places[1] == {
        "key": "garden", "name": "Kitchen garden", "domains": ["nutrition"], "done": 3, "level": 1, "next_at": 10,
    }
    assert [place["done"] for place in places] == [0, 3, 0, 0, 0]
    data = (await bob.get("/api/valley")).json()
    assert data["last"] is None
    assert {place["done"] for place in data["places"]} == {0}
