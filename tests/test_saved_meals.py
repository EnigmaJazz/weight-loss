"""Saved meals: the match of words and names, the endpoints, and "had breakfast"."""

from datetime import date, timedelta
from typing import Any, Optional

import httpx
import pytest
from fastapi import FastAPI

import ai_client
from constants import SAVED_MEAL_NAME_MAX, SAVED_MEALS_MAX
from models import ProposedEntry, SavedMeal
from saved_meals import meal_key, use_saved_meals, whole_text_match
from tests.test_nl_log import FAKE_URL, FakeModel, _raw

TODAY = date(2026, 12, 26)
BREAKFAST = SavedMeal(1, "Breakfast", 420)
CURRY = SavedMeal(2, "Chicken curry", 650)
Pair = tuple[httpx.AsyncClient, httpx.AsyncClient]


# ---- the match ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("  Breakfast! ", "breakfast"),
        ("my usual BREAKFAST", "breakfast"),
        ("The usual", "usual"),
        ("Chicken  curry", "chicken curry"),
        ("Crème brûlée", "crème brûlée"),
        ("?!", ""),
    ],
)
def test_a_key_ignores_case_marks_and_lead_words(name: str, key: str) -> None:
    assert meal_key(name) == key


@pytest.mark.parametrize(
    ("text", "days_ago"),
    [
        ("Breakfast", 0),
        ("had breakfast.", 0),
        ("I've had my usual breakfast today", 0),
        ("breakfast yesterday", 1),
        ("skipped breakfast", None),
        ("had no breakfast", None),
        ("half my breakfast", None),
        ("two breakfasts", None),
        ("porridge for breakfast", None),
        ("breakfast and a coffee", None),
        ("breakfast on Monday", None),
    ],
)
def test_a_text_that_is_only_a_name_is_that_meal(
    text: str, days_ago: Optional[int]
) -> None:
    entry = whole_text_match(text, [CURRY, BREAKFAST], TODAY)
    if days_ago is None:
        assert entry is None
    else:
        day = (TODAY - timedelta(days=days_ago)).isoformat()
        assert entry == ProposedEntry(
            "meal", day, calories=420, description="Breakfast", saved_meal="Breakfast"
        )


def _meal(words: Optional[str], calories: Optional[float], estimated: bool) -> ProposedEntry:
    return ProposedEntry(
        "meal", "2026-12-25",
        calories=calories, calories_estimated=estimated, description=words,
    )


def test_a_named_meal_gets_its_saved_calories() -> None:
    found = [_meal("usual breakfast", 350, True), _meal("chicken curry", None, False)]
    first, second = use_saved_meals(found, [BREAKFAST, CURRY])
    assert (first.calories, first.calories_estimated, first.saved_meal) == (
        420, False, "Breakfast",
    )
    assert first.date == "2026-12-25"
    assert (second.calories, second.saved_meal) == (650, "Chicken curry")


def test_other_entries_do_not_change() -> None:
    entries = [
        _meal("porridge for breakfast", 200, True),
        _meal("breakfast", 600, False),  # the user stated the calories
        _meal(None, 300, True),
        ProposedEntry("exercise", "2026-12-26", exercise_type="walk", duration_min=20),
    ]
    assert use_saved_meals(entries, [BREAKFAST]) == entries


# ---- endpoints --------------------------------------------------------------------


async def _save(client: httpx.AsyncClient, name: str, calories: Any) -> httpx.Response:
    return await client.post("/api/saved-meals", json={"name": name, "calories": calories})


async def _names(client: httpx.AsyncClient) -> list[tuple[str, float]]:
    meals = (await client.get("/api/saved-meals")).json()["meals"]
    return [(meal["name"], meal["calories"]) for meal in meals]


@pytest.mark.asyncio
async def test_saved_meals_need_a_session(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/saved-meals")).status_code == 401
    assert (await _save(client, "Breakfast", 420)).status_code == 401
    assert (await client.delete("/api/saved-meals/1")).status_code == 401


@pytest.mark.asyncio
async def test_the_same_name_gets_the_new_calories(auth_client: httpx.AsyncClient) -> None:
    assert (await _save(auth_client, "breakfast", 400)).status_code == 201
    await _save(auth_client, "Apple", 60)
    await _save(auth_client, " My Breakfast ", 420)
    assert await _names(auth_client) == [("Apple", 60), ("My Breakfast", 420)]
    # A saved meal is not a logged meal.
    assert (await auth_client.get("/api/meals")).json()["entries"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "calories"),
    [("", 400), ("?!", 400), ("x" * (SAVED_MEAL_NAME_MAX + 1), 400), ("Lunch", 0), ("Lunch", 10_001)],
)
async def test_a_bad_saved_meal_is_refused(
    auth_client: httpx.AsyncClient, name: str, calories: float
) -> None:
    assert (await _save(auth_client, name, calories)).status_code == 422
    assert await _names(auth_client) == []


@pytest.mark.asyncio
async def test_a_full_list_still_accepts_a_change(auth_client: httpx.AsyncClient) -> None:
    for number in range(SAVED_MEALS_MAX):
        assert (await _save(auth_client, f"meal {number}", 100)).status_code == 201
    assert (await _save(auth_client, "one more", 100)).status_code == 409
    assert (await _save(auth_client, "meal 0", 200)).status_code == 201
    assert len(await _names(auth_client)) == SAVED_MEALS_MAX


@pytest.mark.asyncio
async def test_users_do_not_share_saved_meals(pair: Pair) -> None:
    alice, bob = pair
    meal_id = (await _save(alice, "Breakfast", 420)).json()["id"]
    assert await _names(bob) == []
    assert (await bob.delete(f"/api/saved-meals/{meal_id}")).status_code == 404
    await _save(bob, "Breakfast", 300)
    assert await _names(alice) == [("Breakfast", 420)]
    assert (await alice.delete(f"/api/saved-meals/{meal_id}")).status_code == 200
    assert await _names(alice) == []
    assert await _names(bob) == [("Breakfast", 300)]


# ---- tell the fox ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_had_breakfast_uses_only_the_meal_of_that_user(
    pair: Pair, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice, bob = pair
    await _save(alice, "Breakfast", 420)
    app.state.ai_url = FAKE_URL
    model = FakeModel(_raw("meal", words="breakfast", calories=350))
    monkeypatch.setattr(ai_client, "complete", model)

    async def tell(client: httpx.AsyncClient, text: str) -> tuple[float, bool, Optional[str]]:
        reply = await client.post("/api/log/parse", json={"text": text})
        (entry,) = reply.json()["entries"]
        return entry["calories"], entry["calories_estimated"], entry["saved_meal"]

    # The whole text is the name, so the model is not asked.
    assert await tell(alice, "had breakfast") == (420, False, "Breakfast")
    assert model.texts == []
    # The model finds the meal in a longer sentence, and the code gives the calories.
    assert await tell(alice, "had breakfast late") == (420, False, "Breakfast")
    assert await tell(bob, "had breakfast") == (350, True, None)
    assert len(model.texts) == 2
