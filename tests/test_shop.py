"""The fox's shop (R7): acorns from finished quests, and what they buy."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

import quests
import shop
from models import ShopPurchase
from quest_catalogue import CATALOGUE


def _finish(db, user_id: int, count: int, domain: str = "wellbeing") -> None:
    key = next(spec.key for spec in CATALOGUE if spec.domain == domain)
    for back in range(count):
        day = date.today() - timedelta(days=back)
        [row] = db.insert_quests(user_id, day.isoformat(), [quests.draft_for_key(key, day)])
        db.update_quest_status(user_id, row.id, "done")


def _items(data) -> dict[str, tuple[bool, bool]]:
    return {item["key"]: (item["owned"], item["in_use"]) for item in data["items"] if item["owned"]}


@pytest.fixture
def open_app(app):
    app.state.shop_open = True
    return app


def test_each_finished_quest_gives_one_acorn_and_the_weigh_in_gives_none():
    """S1: every area of the catalogue counts the same."""
    domains = {spec.domain for spec in CATALOGUE}
    assert shop.balance(dict.fromkeys(domains, 1), []) == len(domains) - 1
    assert shop.balance({"weight": 40, "old_area": 9}, []) == 0


def test_the_balance_uses_the_price_that_the_user_paid():
    """S7, S8: also for a thing that is not in the shop any more."""
    assert shop.balance({"sleep": 30}, [ShopPurchase("scarf", 7, True), ShopPurchase("old", 3, False)]) == 20


def test_keys_are_unique_and_clothes_in_one_slot_are_rivals():
    assert len({item.key for item in shop.ITEMS}) == len(shop.ITEMS)
    scarf, bench = shop.find("scarf", 1), shop.find("bench", 1)
    assert scarf and bench
    assert shop.rivals(scarf) == ["bowtie", "bandana"]
    assert shop.rivals(bench) == []


@pytest.mark.asyncio
async def test_a_closed_shop_shows_and_sells_nothing(app, pair):
    alice, _ = pair
    _finish(app.state.db, app.state.db.get_user_by_username("alice").id, 12)
    assert (await alice.get("/api/shop")).json() == {"open": False, "acorns": 0, "items": []}
    assert (await alice.post("/api/shop/scarf")).status_code == 404
    assert (await alice.put("/api/shop/scarf", json={"in_use": True})).status_code == 404


@pytest.mark.asyncio
async def test_buy_wear_and_change(open_app, client, pair):
    """S2, S4, S5: earlier quests count, and one thing in each slot is in use."""
    assert (await client.get("/api/shop")).status_code == 401
    alice, bob = pair
    db = open_app.state.db
    _finish(db, db.get_user_by_username("alice").id, 25)
    data = (await alice.get("/api/shop")).json()
    assert data["open"] and data["acorns"] == 25 and _items(data) == {}
    assert [item["price"] for item in data["items"]] == [item.price for item in shop.items(1)]

    data = (await alice.post("/api/shop/scarf")).json()
    assert data["acorns"] == 15 and _items(data) == {"scarf": (True, True)}
    data = (await alice.post("/api/shop/bowtie")).json()
    assert data["acorns"] == 5 and _items(data) == {"scarf": (True, False), "bowtie": (True, True)}
    data = (await alice.put("/api/shop/scarf", json={"in_use": True})).json()
    assert data["acorns"] == 5 and _items(data) == {"scarf": (True, True), "bowtie": (True, False)}
    data = (await alice.put("/api/shop/scarf", json={"in_use": False})).json()
    assert _items(data) == {"scarf": (True, False), "bowtie": (True, False)}

    assert (await alice.post("/api/shop/flower")).status_code == 409
    assert (await alice.put("/api/shop/flower", json={"in_use": True})).status_code == 404
    assert (await alice.post("/api/shop/castle")).status_code == 404
    data = (await bob.get("/api/shop")).json()
    assert data["acorns"] == 0 and _items(data) == {}


@pytest.mark.asyncio
async def test_a_second_tap_does_not_pay_again(open_app, pair):
    """S6"""
    alice, _ = pair
    db = open_app.state.db
    _finish(db, db.get_user_by_username("alice").id, 25)
    await alice.post("/api/shop/scarf")
    data = (await alice.post("/api/shop/scarf")).json()
    assert data["acorns"] == 15 and _items(data) == {"scarf": (True, True)}


@pytest.mark.asyncio
async def test_two_purchases_at_the_same_time_cannot_use_the_same_acorns(open_app, pair):
    """S6"""
    db = open_app.state.db
    user_id = db.get_user_by_username("alice").id
    _finish(db, user_id, 10)
    small = [item for item in shop.items(1) if item.price == 10]
    with ThreadPoolExecutor(len(small)) as pool:
        bought = list(pool.map(lambda item: db.buy_item(user_id, item), small))
    assert sorted(bought) == [False, False, True]
    assert len(db.shop_purchases(user_id)) == 1


@pytest.mark.asyncio
async def test_a_later_batch_is_not_for_sale_before_its_release(open_app, pair):
    alice, _ = pair
    db = open_app.state.db
    _finish(db, db.get_user_by_username("alice").id, 25)
    assert (await alice.post("/api/shop/bandana")).status_code == 404
    open_app.state.content_batch = 2
    data = (await alice.post("/api/shop/bandana")).json()
    assert _items(data) == {"bandana": (True, True)}
    assert len(data["items"]) == len(shop.items(2)) < len(shop.ITEMS)
