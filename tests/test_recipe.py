"""Recipe photos: the check of the photo, the reader of the model's answer, and
the endpoint with a fake model."""

import base64
import json
import logging
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import ai_client
import recipe
from constants import (
    RECIPE_MAX_BYTES,
    RECIPE_MAX_INGREDIENTS,
    RECIPE_MAX_SIDE,
    RECIPE_REQUESTS_PER_HOUR,
)
from models import RecipeIngredient, RecipeReading
from tests.test_nl_log import FAKE_URL

Pair = tuple[httpx.AsyncClient, httpx.AsyncClient]


def _jpeg(width: int = 1200, height: int = 1600, marker: int = 0xC0) -> bytes:
    """The start of a JPEG: one APP0 segment, then the segment with the size."""
    app0 = b"\xff\xe0" + (16).to_bytes(2) + b"JFIF" + bytes(10)
    size = b"\x08" + height.to_bytes(2) + width.to_bytes(2) + b"\x01\x01\x11\x00"
    return (
        b"\xff\xd8" + app0
        + bytes([0xFF, marker]) + (len(size) + 2).to_bytes(2) + size + b"\xff\xd9"
    )


def _answer(**fields: Any) -> str:
    beef = {"name": "beef mince", "grams": 500, "kcal_per_100g": 174}
    oil = {"name": "oil", "grams": 15, "kcal_per_100g": 899}
    return json.dumps({
        "title": "Chilli", "servings": 4, "printed_kcal": None,
        "ingredients": [beef, oil], **fields,
    })


# ---- the photo --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "accepted"),
    [
        (_jpeg(), True),
        (_jpeg(marker=0xC2), True),  # progressive
        (_jpeg(RECIPE_MAX_SIDE, RECIPE_MAX_SIDE), True),
        (_jpeg(RECIPE_MAX_SIDE + 1, 10), False),
        (_jpeg(10, 65_535), False),
        (_jpeg(0, 10), False),
        (_jpeg(marker=0xC4), False),  # no segment with a size
        (_jpeg()[:20], False),
        (b"\xff\xd8\xff\xe0\x00\x00" + bytes(40), False),  # a segment of no length
        (b"\x89PNG\r\n\x1a\n" + bytes(40), False),
        (b"", False),
    ],
)
def test_only_a_jpeg_of_a_limited_size_is_accepted(data: bytes, accepted: bool) -> None:
    assert recipe.is_small_jpeg(data) is accepted


# ---- the answer -------------------------------------------------------------------


def test_our_code_calculates_the_calories() -> None:
    assert recipe.read_answer(_answer()) == RecipeReading(
        title="Chilli", servings=4, printed_kcal=None,
        ingredients=[RecipeIngredient("beef mince", 500, 870), RecipeIngredient("oil", 15, 135)],
    )


def test_a_food_without_an_amount_is_kept_so_that_the_page_can_name_it() -> None:
    oil = {"name": "oil", "amount": "100g", "grams": 100, "kcal_per_100g": 900}
    rice = {"name": "rice", "amount": None, "grams": 300, "kcal_per_100g": 130}
    reading = recipe.read_answer(_answer(ingredients=[oil, rice]))
    assert reading and reading.left_out == 0
    assert reading.ingredients == [RecipeIngredient("oil", 100, 900), RecipeIngredient("rice", 0, 0)]


def test_printed_calories_need_no_ingredients() -> None:
    reading = recipe.read_answer(_answer(printed_kcal=380, ingredients=[]))
    assert reading and reading.printed_kcal == 380


def test_a_photo_without_a_recipe_gives_nothing() -> None:
    assert recipe.read_answer(_answer(ingredients=[])) is None
    water = {"name": "water", "grams": 500, "kcal_per_100g": 0}
    assert recipe.read_answer(_answer(ingredients=[water])) is None


@pytest.mark.parametrize("bad", [None, "x", True, -5, 1e30, [], {}])
def test_values_that_are_not_possible_are_left_out(bad: Any) -> None:
    good = {"name": "oil", "grams": 100, "kcal_per_100g": 900}
    items = [
        bad, good, {**good, "grams": bad}, {**good, "kcal_per_100g": bad}, {**good, "name": bad},
    ]
    if bad == "x":
        items.pop()  # a possible name
    reading = recipe.read_answer(
        _answer(title=bad, servings=bad, printed_kcal=bad, ingredients=items)
    )
    assert reading
    assert reading.ingredients == [RecipeIngredient("oil", 100, 900)]
    assert reading.left_out == len(items) - 1
    assert reading.servings is None and reading.printed_kcal is None


def test_the_answer_has_limits() -> None:
    oil = {"name": "o" * 500, "grams": 1, "kcal_per_100g": 900}
    reading = recipe.read_answer(_answer(title="t" * 500, ingredients=[oil] * 200))
    assert reading and len(reading.title) == 60
    assert len(reading.ingredients) == RECIPE_MAX_INGREDIENTS
    assert len(reading.ingredients[0].name) == 60


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"ingredients": 1}', "[" * 100_000])
def test_an_answer_of_the_wrong_shape_is_an_error(content: str) -> None:
    with pytest.raises(ValueError):
        recipe.read_answer(content)


# ---- endpoint ----------------------------------------------------------------------


class FakeReader:
    """Stands in for ai_client.complete and keeps the photos that it got."""

    def __init__(self) -> None:
        self.content = _answer()
        self.photos: list[bytes] = []

    async def __call__(self, url: str, body: dict[str, Any]) -> str:
        (part,) = body["messages"][1]["content"]
        head, _, data = part["image_url"]["url"].partition(",")
        assert (url, head) == (FAKE_URL, "data:image/jpeg;base64")
        self.photos.append(base64.b64decode(data))
        return self.content


@pytest.fixture
def reader(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeReader:
    app.state.ai_url = FAKE_URL
    fake = FakeReader()
    monkeypatch.setattr(ai_client, "complete", fake)
    return fake


async def _read(client: httpx.AsyncClient, photo: bytes) -> httpx.Response:
    return await client.post(
        "/api/recipe/read", content=photo, headers={"Content-Type": "image/jpeg"}
    )


@pytest.mark.asyncio
async def test_a_photo_gives_a_recipe_and_stores_nothing(
    auth_client: httpx.AsyncClient, reader: FakeReader
) -> None:
    resp = await _read(auth_client, _jpeg())
    assert resp.status_code == 200
    assert resp.json()["recipe"] == {
        "title": "Chilli", "servings": 4, "printed_kcal": None, "left_out": 0,
        "ingredients": [
            {"name": "beef mince", "grams": 500, "kcal": 870},
            {"name": "oil", "grams": 15, "kcal": 135},
        ],
    }
    assert reader.photos == [_jpeg()]
    assert (await auth_client.get("/api/meals")).json()["entries"] == []
    assert (await auth_client.get("/api/saved-meals")).json()["meals"] == []
    reader.content = _answer(ingredients=[])
    assert (await _read(auth_client, _jpeg())).json() == {"recipe": None}


@pytest.mark.asyncio
async def test_a_photo_needs_a_session_and_a_model(
    client: httpx.AsyncClient, reader: FakeReader
) -> None:
    assert (await _read(client, _jpeg())).status_code == 401
    assert reader.photos == []


@pytest.mark.asyncio
async def test_recipe_photos_are_off_without_an_address(
    auth_client: httpx.AsyncClient,
) -> None:
    assert (await _read(auth_client, _jpeg())).status_code == 503


@pytest.mark.asyncio
async def test_a_bad_photo_does_not_reach_the_model(
    auth_client: httpx.AsyncClient, reader: FakeReader
) -> None:
    assert (await _read(auth_client, b"GIF89a")).status_code == 422
    assert (await _read(auth_client, _jpeg(9000, 9000))).status_code == 422
    big = _jpeg() + bytes(RECIPE_MAX_BYTES)
    assert (await _read(auth_client, big)).status_code == 413
    assert reader.photos == []


@pytest.mark.asyncio
async def test_a_bad_answer_is_503_and_is_not_logged(
    auth_client: httpx.AsyncClient, reader: FakeReader, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader.content = "secret recipe"
    assert (await _read(auth_client, _jpeg())).status_code == 503
    assert "no usable answer" in caplog.text and "secret" not in caplog.text


@pytest.mark.asyncio
async def test_photos_have_a_limit_for_each_user(pair: Pair, reader: FakeReader) -> None:
    alice, bob = pair
    for _ in range(RECIPE_REQUESTS_PER_HOUR):
        assert (await _read(alice, _jpeg())).status_code == 200
    assert (await _read(alice, _jpeg())).status_code == 429
    assert (await _read(bob, _jpeg())).status_code == 200
