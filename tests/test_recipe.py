"""Recipe photos: the check of the photo and the reader of the model's answer for
a single reading. test_recipe_jobs.py has the endpoint."""

import json
from typing import Any

import pytest

import recipe
from constants import (
    RECIPE_MAX_INGREDIENTS,
    PHOTO_MAX_SIDE,
)
from models import PhotoFood, RecipeReading


def jpeg(width: int = 1200, height: int = 1600, marker: int = 0xC0) -> bytes:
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
        (jpeg(), True),
        (jpeg(marker=0xC2), True),  # progressive
        (jpeg(PHOTO_MAX_SIDE, PHOTO_MAX_SIDE), True),
        (jpeg(PHOTO_MAX_SIDE + 1, 10), False),
        (jpeg(10, 65_535), False),
        (jpeg(0, 10), False),
        (jpeg(marker=0xC4), False),  # no segment with a size
        (jpeg()[:20], False),
        (b"\xff\xd8\xff\xe0\x00\x00" + bytes(40), False),  # a segment of no length
        (b"\x89PNG\r\n\x1a\n" + bytes(40), False),
        (b"", False),
    ],
)
def test_only_a_jpeg_of_a_limited_size_is_accepted(data: bytes, accepted: bool) -> None:
    assert recipe.is_small_jpeg(data) is accepted


def test_a_recipe_can_have_a_larger_limit() -> None:
    assert recipe.is_small_jpeg(jpeg(3000, 2000), 3000)
    assert not recipe.is_small_jpeg(jpeg(3001, 2000), 3000)


# ---- the answer -------------------------------------------------------------------


def test_our_code_calculates_the_calories() -> None:
    assert recipe.read_answer(_answer()) == RecipeReading(
        title="Chilli", servings=4, printed_kcal=None,
        ingredients=[PhotoFood("beef mince", 500, 870), PhotoFood("oil", 15, 135)],
    )


def test_a_food_without_an_amount_is_kept_so_that_the_page_can_name_it() -> None:
    oil = {"name": "oil", "amount": "100g", "grams": 100, "kcal_per_100g": 900}
    rice = {"name": "rice", "amount": None, "grams": 300, "kcal_per_100g": 130}
    reading = recipe.read_answer(_answer(ingredients=[oil, rice]))
    assert reading and reading.left_out == 0
    assert reading.ingredients == [PhotoFood("oil", 100, 900), PhotoFood("rice", 0, 0)]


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
    assert reading.ingredients == [PhotoFood("oil", 100, 900)]
    assert reading.left_out == len(items) - 1
    assert reading.servings is None and reading.printed_kcal is None


def test_oil_never_has_more_calories_than_pure_fat() -> None:
    oil = {"name": "oil", "grams": 50, "kcal_per_100g": 920}
    assert recipe.read_food(oil) == PhotoFood("oil", 50, 450)
    assert recipe.read_food({**oil, "kcal_per_100g": 9200}) is None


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
