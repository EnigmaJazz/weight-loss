"""Packets with a barcode: the rows of the list, the file, the script and the endpoint."""

import gzip
import io
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Optional

import httpx
import pytest
from fastapi import FastAPI

import packet_list
import packets
from models import PacketFood
from scripts.update_packet_list import uk_foods

BEANS = "5000157024671"
ROW = {
    "code": BEANS, "product_name": " Baked  Beans ", "brands": "Heinz,Kraft",
    "quantity": "415 g", "product_quantity": "415", "serving_quantity": "207.5",
    "energy-kcal_100g": "81", "energy_100g": "339", "proteins_100g": "4.8",
    "carbohydrates_100g": "12.5", "sugars_100g": "4.3", "fat_100g": "0.4",
    "saturated-fat_100g": "0.1", "fiber_100g": "3.9", "salt_100g": "0.6",
    "countries_tags": "en:france,en:united-kingdom", "unique_scans_n": "7",
}


def _food(**changes: str) -> Optional[PacketFood]:
    found = packets.read_row({**ROW, **changes})
    return found[1] if found else None


# ---- the barcode and the row ---------------------------------------------------------


def test_each_spelling_of_a_barcode_has_one_key() -> None:
    assert packets.code_key(BEANS) == BEANS
    # An American code has 12 digits, and some readers add a zero.
    assert packets.code_key("036000291452") == packets.code_key("0036000291452") == "36000291452"
    assert packets.code_key("01089677") == "1089677"  # an own-brand code with 8 digits


@pytest.mark.parametrize("code", ["", "5000157024672", "1234567", "0" * 13, "5" * 15, "５000157024671"])
def test_a_wrong_barcode_has_no_key(code: str) -> None:
    assert packets.code_key(code) is None


def test_a_row_becomes_a_food() -> None:
    assert packets.read_row(ROW) == (BEANS, PacketFood(
        "Baked Beans", "Heinz", "g", 415, 207.5, 81, 4.8, 12.5, 4.3, 0.4, 0.1, 3.9, 0.6
    ))


def test_kilojoules_count_when_the_calories_are_missing() -> None:
    food = _food(**{"energy-kcal_100g": ""})
    assert food and food.kcal == 81.0


@pytest.mark.parametrize("changes", [
    {"code": "5000157024672"}, {"product_name": " "},
    {"energy-kcal_100g": "", "energy_100g": ""},
    {"energy-kcal_100g": "nan", "energy_100g": "inf"},
    {"energy-kcal_100g": "8100", "energy_100g": "-1"},
    {"code": "0212345000003"},  # weighed in the shop: the number holds the price
])
def test_a_row_that_the_app_cannot_use_is_dropped(changes: dict[str, str]) -> None:
    assert _food(**changes) is None


def test_bad_or_missing_nutrients_are_unknown_and_not_zero() -> None:
    food = _food(proteins_100g="", fiber_100g="abc", salt_100g="101", serving_quantity="0")
    assert food
    assert (food.protein, food.fibre, food.salt, food.serving) == (None, None, None, None)
    assert not food.doubtful


def test_calories_that_do_not_fit_the_nutrients_are_doubtful() -> None:
    food = _food(**{"energy-kcal_100g": "339"})  # kilojoules in the wrong field
    assert food and food.doubtful


@pytest.mark.parametrize("quantity,unit", [
    ("1.5 l", "ml"), ("330ml", "ml"), ("70 cl", "ml"), ("4 pints", "ml"),
    ("500 g", "g"), ("2 large eggs", "g"), ("", "g"),
])
def test_a_drink_is_in_millilitres(quantity: str, unit: str) -> None:
    food = _food(quantity=quantity)
    assert food and food.unit == unit


# ---- the file ------------------------------------------------------------------------


@pytest.fixture
def food_file(app: FastAPI) -> str:
    food = _food()
    assert food
    packet_list.write(app.state.packet_list, [(BEANS, 1, food)])
    return app.state.packet_list


def test_the_file_keeps_the_product_with_more_scans(tmp_path: Path) -> None:
    path = str(tmp_path / "list.db")
    first, second, third = _food(), _food(product_name="More"), _food(product_name="Less")
    assert first and second and third
    second.doubtful = True
    assert packet_list.write(path, [("1", 5, first), ("1", 9, second), ("1", 2, third)]) == 1
    assert packet_list.find(path, "1") == second
    assert packet_list.find(path, "2") is None


def test_a_broken_update_keeps_the_old_file(food_file: str) -> None:
    food = _food()
    assert food

    def broken() -> Iterator[tuple[str, int, PacketFood]]:
        yield "1", 1, food
        raise OSError("the download stopped")

    with pytest.raises(OSError):
        packet_list.write(food_file, broken())
    assert packet_list.find(food_file, BEANS) == food


def test_the_script_keeps_the_foods_of_the_uk() -> None:
    rows = [ROW, {**ROW, "countries_tags": "en:france"}, {**ROW, "product_name": 'A "quote'}]
    lines = ["\t".join(ROW), *("\t".join(row.values()) for row in rows)]
    source = io.BytesIO(gzip.compress("\n".join(lines).encode()))
    assert [(key, scans, food.name) for key, scans, food in uk_foods(source)] == [
        (BEANS, 7, "Baked Beans"), (BEANS, 7, 'A "quote'),
    ]


# ---- the endpoint --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_known_packet_gives_the_food_and_stores_nothing(
    auth_client: httpx.AsyncClient, food_file: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    assert (await auth_client.get("/api/packet")).json() == {"enabled": True}
    food = (await auth_client.post("/api/packet", json={"code": BEANS})).json()["food"]
    assert (food["name"], food["kcal"], food["pack"], food["doubtful"]) == ("Baked Beans", 81, 415, False)
    assert (await auth_client.get("/api/meals")).json()["entries"] == []
    assert BEANS not in caplog.text


@pytest.mark.asyncio
async def test_an_unknown_or_wrong_barcode_gives_null(
    auth_client: httpx.AsyncClient, food_file: str
) -> None:
    for code in ("5010029000023", "5000157024672"):
        assert (await auth_client.post("/api/packet", json={"code": code})).json() == {"food": None}
    for code in ("123", "x" * 13, "1" * 15, 5000157024671):
        assert (await auth_client.post("/api/packet", json={"code": code})).status_code == 422


@pytest.mark.asyncio
async def test_packets_need_a_session_and_the_file(
    client: httpx.AsyncClient, auth_client: httpx.AsyncClient
) -> None:
    assert (await client.get("/api/packet")).status_code == 401
    assert (await client.post("/api/packet", json={"code": BEANS})).status_code == 401
    assert (await auth_client.get("/api/packet")).json() == {"enabled": False}
    assert (await auth_client.post("/api/packet", json={"code": BEANS})).status_code == 503
