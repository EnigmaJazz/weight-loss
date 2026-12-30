"""Food in packets: one row of the Open Food Facts list -> a checked food.

Pure, no I/O. Anyone can edit Open Food Facts, so every value is untrusted: a
row without usable calories is dropped, and a row whose calories do not fit its
nutrients is marked, so that the app asks the user to read the packet."""

import re
from collections.abc import Mapping
from typing import Optional

from constants import PACKET_MAX_AMOUNT, PACKET_NAME_MAX
from models import PacketFood

_KJ_PER_KCAL = 4.184
_LIQUID = re.compile(r"\d\s*(?:ml|cl|l|litres?|liters?|pints?)\b", re.IGNORECASE)


def code_key(code: str) -> Optional[str]:
    """One key for each spelling of a barcode (12 and 13 digits differ only in
    zeros), or None when the check digit is wrong."""
    if not re.fullmatch(r"[0-9]{8,14}", code):
        return None
    digits = [int(digit) for digit in reversed(code)]
    if (sum(digits[::2]) + 3 * sum(digits[1::2])) % 10:
        return None
    return code.lstrip("0") or None


def _is_shop_label(code: str) -> bool:
    """A shop prints these for food that it weighs. The number holds the price."""
    return len(code) > 8 and code.zfill(13)[-13:].startswith(("2", "02"))


def _value(row: Mapping[str, str], field: str, most: float) -> Optional[float]:
    try:
        value = float(row.get(field) or "")
    except ValueError:
        return None
    return round(value, 2) if 0 <= value <= most else None  # NaN is not in the range


def _amount(row: Mapping[str, str], field: str) -> Optional[float]:
    value = _value(row, field, PACKET_MAX_AMOUNT)
    return value if value and value >= 1 else None


def _is_doubtful(food: PacketFood) -> bool:
    """Whether the calories are far from the sum of the nutrients. A label may
    count alcohol and polyols, so a missing nutrient gives no answer."""
    if food.protein is None or food.carbs is None or food.fat is None:
        return False
    total = 4 * food.protein + 4 * food.carbs + 9 * food.fat + 2 * (food.fibre or 0)
    return abs(food.kcal - total) > max(20, 0.2 * max(food.kcal, total))


def read_row(row: Mapping[str, str]) -> Optional[tuple[str, PacketFood]]:
    """The key and the food of one row, or None if the app cannot use the row."""
    code = row.get("code") or ""
    key = code_key(code)
    if key is None or _is_shop_label(code):
        return None
    name = " ".join((row.get("product_name") or "").split())[:PACKET_NAME_MAX]
    kcal = _value(row, "energy-kcal_100g", 900)
    if kcal is None:
        energy = _value(row, "energy_100g", 900 * _KJ_PER_KCAL)
        kcal = None if energy is None else round(energy / _KJ_PER_KCAL, 1)
    if not name or kcal is None:
        return None
    food = PacketFood(
        name=name,
        brand=" ".join((row.get("brands") or "").split(",")[0].split())[:PACKET_NAME_MAX],
        unit="ml" if _LIQUID.search(row.get("quantity") or "") else "g",
        pack=_amount(row, "product_quantity"),
        serving=_amount(row, "serving_quantity"),
        kcal=kcal,
        protein=_value(row, "proteins_100g", 100),
        carbs=_value(row, "carbohydrates_100g", 100),
        sugar=_value(row, "sugars_100g", 100),
        fat=_value(row, "fat_100g", 100),
        saturates=_value(row, "saturated-fat_100g", 100),
        fibre=_value(row, "fiber_100g", 100),
        salt=_value(row, "salt_100g", 100),
    )
    food.doubtful = _is_doubtful(food)
    return key, food
