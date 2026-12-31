"""Calories from a photo of a plate: the request, the reader and the endpoint."""

import base64
import json
import logging
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import ai_client
import plate
from constants import PHOTO_MAX_BYTES, PHOTO_REQUESTS_PER_HOUR, PLATE_MAX_FOODS
from models import PhotoFood, PlateReading

Pair = tuple[httpx.AsyncClient, httpx.AsyncClient]
FAKE_URL = "http://model.test/v1"
JPEG = b"\xff\xd8\xff\xc0\x00\x11\x08\x06\x40\x04\xb0\x01\x01\x11\x00\xff\xd9"
EGGS = {"name": "eggs", "grams": 100, "kcal_per_100g": 150}
TOAST = {"name": "toast", "grams": 50, "kcal_per_100g": 260}


def _answer(*foods: Any) -> str:
    return json.dumps({"foods": foods})


# ---- the request and the answer ---------------------------------------------------


def test_the_model_gets_only_the_facts_that_the_user_gave() -> None:
    def content(name: str, weight: Any) -> list[dict[str, Any]]:
        return plate.build_request(JPEG, name, weight)["messages"][1]["content"]

    assert len(content("", None)) == 1
    assert content("Eggs", None)[1]["text"] == "The meal is: Eggs."
    assert content("Eggs", 300.4)[1]["text"] == (
        "The meal is: Eggs. The food weighs 300 g in total, without the plate."
    )


def test_without_a_weight_the_guess_of_the_model_counts() -> None:
    assert plate.read_answer(_answer(EGGS, TOAST), None) == PlateReading(
        foods=[PhotoFood("eggs", 100, 150), PhotoFood("toast", 50, 130)], weighed=False
    )


def test_the_weight_from_the_scales_corrects_every_food() -> None:
    assert plate.read_answer(_answer(EGGS, TOAST), 300) == PlateReading(
        foods=[PhotoFood("eggs", 200, 300), PhotoFood("toast", 100, 260)], weighed=True
    )


def test_a_plate_without_calories_gives_nothing() -> None:
    water = {"name": "water", "grams": 300, "kcal_per_100g": 0}
    nothing = {**EGGS, "grams": 0}
    for foods in ([], [water], [nothing], ["x", None, {**EGGS, "grams": -5}]):
        assert plate.read_answer(_answer(*foods), 300) is None


def test_the_answer_has_a_limit() -> None:
    reading = plate.read_answer(_answer(*[EGGS] * 200), None)
    assert reading and len(reading.foods) == PLATE_MAX_FOODS


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"foods": 3}', "[" * 100_000])
def test_an_answer_with_a_wrong_shape_is_an_error(content: str) -> None:
    with pytest.raises(ValueError):
        plate.read_answer(content, None)


# ---- endpoint ----------------------------------------------------------------------


class FakeModel:
    """Stands in for ai_client.complete and keeps what it got."""

    def __init__(self) -> None:
        self.content = _answer(EGGS, TOAST)
        self.asked: list[list[dict[str, Any]]] = []

    async def __call__(self, url: str, body: dict[str, Any]) -> str:
        assert url == FAKE_URL
        self.asked.append(body["messages"][1]["content"])
        return self.content


@pytest.fixture
def model(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    app.state.ai_url = FAKE_URL
    fake = FakeModel()
    monkeypatch.setattr(ai_client, "complete", fake)
    return fake


async def _read(client: httpx.AsyncClient, jpeg: bytes = JPEG, **fields: Any) -> httpx.Response:
    body = {"photo": base64.b64encode(jpeg).decode(), **fields}
    return await client.post("/api/plate/read", json=body)


@pytest.mark.asyncio
async def test_a_photo_gives_the_foods_and_stores_nothing(
    auth_client: httpx.AsyncClient, model: FakeModel
) -> None:
    resp = await _read(auth_client, name=" Eggs on toast ", weight_g=300)
    assert resp.status_code == 200
    assert resp.json()["plate"] == {
        "weighed": True,
        "foods": [
            {"name": "eggs", "grams": 200, "kcal": 300, "nutrients": None},
            {"name": "toast", "grams": 100, "kcal": 260, "nutrients": None},
        ],
    }
    photo, facts = model.asked[0]
    assert photo["image_url"]["url"].endswith(base64.b64encode(JPEG).decode())
    assert facts["text"].startswith("The meal is: Eggs on toast.")
    assert (await auth_client.get("/api/meals")).json()["entries"] == []
    model.content = _answer()
    assert (await _read(auth_client)).json() == {"plate": None}


@pytest.mark.asyncio
async def test_a_photo_needs_a_session_and_a_model(
    client: httpx.AsyncClient, model: FakeModel
) -> None:
    assert (await _read(client)).status_code == 401
    assert model.asked == []


@pytest.mark.asyncio
async def test_plate_photos_are_off_without_an_address(auth_client: httpx.AsyncClient) -> None:
    assert (await _read(auth_client)).status_code == 503


@pytest.mark.asyncio
async def test_a_bad_request_does_not_reach_the_model(
    auth_client: httpx.AsyncClient, model: FakeModel
) -> None:
    assert (await _read(auth_client, b"GIF89a")).status_code == 422
    bad: tuple[dict[str, Any], ...] = (
        {"weight_g": 0}, {"weight_g": 5001}, {"weight_g": "x"}, {"name": "n" * 61},
        {"photo": "not base64!"}, {"other": 1},
    )
    for fields in bad:
        resp = await _read(auth_client, JPEG, **fields)
        assert resp.status_code == 422, fields
    assert (await auth_client.post("/api/plate/read", content=b"{")).status_code == 422
    assert (await _read(auth_client, JPEG + bytes(PHOTO_MAX_BYTES + 2000))).status_code == 413
    assert model.asked == []


@pytest.mark.asyncio
async def test_a_bad_answer_is_503_and_is_not_logged(
    auth_client: httpx.AsyncClient, model: FakeModel, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    model.content = "secret answer"
    assert (await _read(auth_client, name="secret meal")).status_code == 503
    assert "no usable answer" in caplog.text and "secret" not in caplog.text


@pytest.mark.asyncio
async def test_plates_and_recipes_share_one_limit_for_each_user(
    pair: Pair, model: FakeModel
) -> None:
    alice, bob = pair
    for _ in range(PHOTO_REQUESTS_PER_HOUR):
        assert (await _read(alice)).status_code == 200
    assert (await _read(alice)).status_code == 429
    recipe = await alice.post("/api/recipe/read?date=2026-12-27", content=JPEG)
    assert recipe.status_code == 429
    assert (await _read(bob)).status_code == 200
