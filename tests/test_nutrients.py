"""Nutrients of meals: the rule for an edit, the stored values, saved meals, and friends."""

import sqlite3
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest
from fastapi import FastAPI

from database import Database
from models import MealEntry, Nutrients
from nutrients import after_edit, from_text, to_text
from tests.test_nl_log import FAKE_URL

BEANS = Nutrients(protein=9.6, fibre=7.8, salt=1.2)
BEANS_JSON = {
    "protein": 9.6, "carbs": None, "sugar": None, "fat": None,
    "saturates": None, "fibre": 7.8, "salt": 1.2,
}
MEAL = {"date": "2026-12-30", "calories": 162, "description": "Beans"}


# ---- the rule ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("calories", "description", "expected"),
    [
        (162, "Beans", BEANS),
        (162, "Baked beans", BEANS),  # only a better name
        (81, " beans ", Nutrients(protein=4.8, fibre=3.9, salt=0.6)),  # half of it
        (300, "Beans on toast", None),  # a different meal
    ],
)
def test_an_edit_keeps_scales_or_drops_the_nutrients(
    calories: float, description: str, expected: Optional[Nutrients]
) -> None:
    old = MealEntry(1, "2026-12-30", 162, "", description="Beans", nutrients=BEANS)
    assert after_edit(old, calories, description) == expected


def test_a_meal_without_nutrients_gets_none_from_an_edit() -> None:
    assert after_edit(MealEntry(1, "2026-12-30", 162, ""), 81, None) is None


def test_the_text_holds_only_known_values() -> None:
    assert to_text(BEANS) == '{"protein": 9.6, "fibre": 7.8, "salt": 1.2}'
    assert from_text(to_text(BEANS)) == BEANS
    assert to_text(None) is None and to_text(Nutrients()) is None
    assert from_text(None) is None


def test_zero_is_a_known_value() -> None:
    assert from_text(to_text(Nutrients(fibre=0))) == Nutrients(fibre=0)


# ---- the database -----------------------------------------------------------------


def test_an_old_database_keeps_its_meals(tmp_path: Path) -> None:
    path = str(tmp_path / "old.db")
    db = Database(path)
    db.init_schema()
    user = db.create_user("alice", "hash", "salt")
    db.insert_meal(user.id, "2026-12-30", 500, description="Curry")
    db.save_meal(user.id, "Curry", "curry", 500)
    db.close()
    with sqlite3.connect(path) as conn:
        for table in ("meal_entries", "saved_meals"):
            conn.execute(f"ALTER TABLE {table} DROP COLUMN nutrients")
    conn.close()
    for _ in range(2):  # the second start changes nothing
        db = Database(path)
        db.init_schema()
        (meal,), (saved,) = db.list_meals(user.id), db.list_saved_meals(user.id)
        assert (meal.calories, meal.description, meal.nutrients) == (500, "Curry", None)
        assert (saved.name, saved.calories, saved.nutrients) == ("Curry", 500, None)
        db.close()


# ---- endpoints --------------------------------------------------------------------


async def _add(client: httpx.AsyncClient, **more: Any) -> dict[str, Any]:
    reply = await client.post("/api/meals", json={**MEAL, **more})
    assert reply.status_code == 201, reply.text
    return reply.json()


@pytest.mark.asyncio
async def test_a_meal_keeps_its_nutrients(auth_client: httpx.AsyncClient) -> None:
    await _add(auth_client)
    await _add(auth_client, nutrients={"protein": 9.6, "fibre": 7.8, "salt": 1.2})
    entries = (await auth_client.get("/api/meals")).json()["entries"]
    assert [entry["nutrients"] for entry in entries] == [BEANS_JSON, None]


@pytest.mark.asyncio
async def test_an_edit_changes_the_nutrients_with_the_amount(
    auth_client: httpx.AsyncClient,
) -> None:
    meal = await _add(auth_client, nutrients=BEANS_JSON)
    url = f"/api/meals/{meal['id']}"
    # A client that sends no food name does not change the food.
    reply = await auth_client.put(url, json={"date": MEAL["date"], "calories": 81})
    assert reply.json()["nutrients"]["protein"] == 4.8
    reply = await auth_client.put(url, json={**MEAL, "calories": 400, "description": "Pizza"})
    assert reply.json()["nutrients"] is None
    # The server decides, so an edit cannot send its own.
    assert (await auth_client.put(url, json={**MEAL, "nutrients": BEANS_JSON})).status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "nutrients", [{"protein": -1}, {"protein": 20_001}, {"protein": "NaN"}, {"iron": 1}, [1]]
)
async def test_wrong_nutrients_are_refused(
    auth_client: httpx.AsyncClient, nutrients: Any
) -> None:
    for url, body in (("/api/meals", MEAL), ("/api/saved-meals", {"name": "Beans", "calories": 162})):
        reply = await auth_client.post(url, json={**body, "nutrients": nutrients})
        assert reply.status_code == 422


@pytest.mark.asyncio
async def test_a_saved_meal_gives_its_nutrients_to_the_fox(
    auth_client: httpx.AsyncClient, app: FastAPI
) -> None:
    body = {"name": "Beans", "calories": 162, "nutrients": BEANS_JSON}
    assert (await auth_client.post("/api/saved-meals", json=body)).json()["nutrients"] == BEANS_JSON
    app.state.ai_url = FAKE_URL
    reply = await auth_client.post("/api/log/parse", json={"text": "had beans"})
    assert reply.json()["entries"][0]["nutrients"] == BEANS_JSON
    # The same name again replaces everything, so old nutrients do not stay.
    await auth_client.post("/api/saved-meals", json={"name": "Beans", "calories": 300})
    (meal,) = (await auth_client.get("/api/saved-meals")).json()["meals"]
    assert (meal["calories"], meal["nutrients"]) == (300, None)
