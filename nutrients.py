"""The nutrients of a meal: how they are stored, and what an edit does to them.

Pure, no I/O. The same rule for a changed amount is in ``static/format.js``
(``keptNutrients``), for a meal that is not saved yet."""

import json
from dataclasses import asdict
from typing import Optional

from models import MealEntry, Nutrients


def to_text(nutrients: Optional[Nutrients]) -> Optional[str]:
    """The known values as JSON, or None when no value is known."""
    if nutrients is None:
        return None
    known = {name: value for name, value in asdict(nutrients).items() if value is not None}
    return json.dumps(known) if known else None


def from_text(text: Optional[str]) -> Optional[Nutrients]:
    return Nutrients(**json.loads(text)) if text else None


def after_edit(
    old: MealEntry, calories: float, description: Optional[str]
) -> Optional[Nutrients]:
    """New calories for the same food mean a different amount, so the nutrients
    change with them. New calories and a new name mean a different meal, and its
    nutrients are not known."""
    if old.nutrients is None or calories == old.calories:
        return old.nutrients
    if (description or "").strip().casefold() != (old.description or "").strip().casefold():
        return None
    factor = calories / old.calories
    return Nutrients(**{
        name: None if value is None else round(value * factor, 2)
        for name, value in asdict(old.nutrients).items()
    })
