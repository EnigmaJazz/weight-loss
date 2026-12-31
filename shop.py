"""The fox's shop (R7), pure — no I/O. Finished quests give acorns, and acorns buy
clothes for the fox and things for the valley.

One finished quest gives one acorn, easy or hard. Minutes, steps, calories and
weight never count, and the weigh-in gives none. Acorns never expire and nothing
takes them away. There is no luck and no offer that ends.
"""

from typing import Iterable, Mapping, Optional

from models import ShopItem, ShopPurchase, ShopRow
from valley import PLACES

# The areas whose quests give an acorn: the same as in the valley.
DOMAINS: tuple[str, ...] = tuple(domain for place in PLACES for domain in place.domains)

# The fox wears one thing in each slot. Things of the valley stand side by side.
VALLEY_SLOT = "valley"

# The drawings are in static/index.html: "wear-<key>" in the fox, and
# "thing-<key>" for the valley. A purchase keeps the price that the user paid.
ITEMS: tuple[ShopItem, ...] = (
    ShopItem("scarf", "Scarf", "neck", 10),
    ShopItem("bowtie", "Bow tie", "neck", 10),
    ShopItem("flower", "Flower", "head", 10),
    ShopItem("sunhat", "Sun hat", "head", 20),
    ShopItem("woollyhat", "Woolly hat", "head", 20),
    ShopItem("glasses", "Glasses", "face", 20),
    ShopItem("lantern", "Lantern", VALLEY_SLOT, 30),
    ShopItem("bench", "Bench", VALLEY_SLOT, 30),
    ShopItem("kite", "Kite", VALLEY_SLOT, 30),
    ShopItem("balloon", "Hot-air balloon", VALLEY_SLOT, 60),
    ShopItem("bandana", "Bandana", "neck", 10, 2),
    ShopItem("partyhat", "Party hat", "head", 10, 2),
    ShopItem("sunglasses", "Sunglasses", "face", 20, 2),
    ShopItem("wellies", "Wellies", "feet", 20, 2),
    ShopItem("campfire", "Campfire", VALLEY_SLOT, 30, 2),
    ShopItem("picnic", "Picnic", VALLEY_SLOT, 30, 2),
    ShopItem("windmill", "Windmill", VALLEY_SLOT, 60, 2),
    ShopItem("beret", "Beret", "head", 20, 3),
    ShopItem("flowercrown", "Flower crown", "head", 30, 3),
    ShopItem("headphones", "Headphones", "head", 30, 3),
    ShopItem("cape", "Cape", "back", 40, 3),
    ShopItem("beehive", "Beehive", VALLEY_SLOT, 30, 3),
    ShopItem("snowman", "Snowman", VALLEY_SLOT, 30, 3),
    ShopItem("rainbow", "Rainbow", VALLEY_SLOT, 60, 3),
)


def items(batch: int) -> list[ShopItem]:
    """The things of the released batches."""
    return [item for item in ITEMS if item.batch <= batch]


def find(key: str, batch: int) -> Optional[ShopItem]:
    return next((item for item in items(batch) if item.key == key), None)


def rivals(item: ShopItem) -> list[str]:
    """The other things in the same slot of the fox, which come off when this
    one goes on."""
    if item.slot == VALLEY_SLOT:
        return []
    return [other.key for other in ITEMS if other.slot == item.slot and other.key != item.key]


def balance(done: Mapping[str, int], purchases: Iterable[ShopPurchase]) -> int:
    """The acorns of the finished quests in each domain, minus the prices paid."""
    return sum(done.get(domain, 0) for domain in DOMAINS) - sum(bought.price for bought in purchases)


def rows(purchases: Iterable[ShopPurchase], batch: int) -> list[ShopRow]:
    """Everything in the shop, and what this user has and uses."""
    used = {bought.item: bought.in_use for bought in purchases}
    return [
        ShopRow(item.key, item.name, item.slot, item.price, item.key in used, used.get(item.key, False))
        for item in items(batch)
    ]
