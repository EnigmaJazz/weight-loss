"""Saved meals: match the words of a user with the names of their saved meals.

Pure, no I/O. Code does the match, not the model, so a saved meal always gives
the calories that the user set."""

import re
from datetime import date, timedelta
from typing import Optional

from models import ProposedEntry, SavedMeal

# Words before a name that do not change which meal it is: "had my usual breakfast".
_LEAD_WORDS = frozenset(
    "i ve just also had ate eaten my the a an some usual normal regular".split()
)
_LAST_WORD_DAYS = {"today": 0, "yesterday": 1}


def meal_key(name: str) -> str:
    """The form of a name that two spellings of the same meal share. It is
    empty if the name has no letter or number."""
    words = re.findall(r"\w+", name.casefold())
    while len(words) > 1 and words[0] in _LEAD_WORDS:
        del words[0]
    return " ".join(words)


def _proposal(meal: SavedMeal, day: Optional[str]) -> ProposedEntry:
    return ProposedEntry(
        "meal", day,
        calories=meal.calories, description=meal.name, saved_meal=meal.name,
        nutrients=meal.nutrients,
    )


def whole_text_match(
    text: str, saved: list[SavedMeal], today: date
) -> Optional[ProposedEntry]:
    """The entry for a text that is only the name of a saved meal, with or
    without a day: "breakfast", "had breakfast yesterday"."""
    key = meal_key(text)
    name, _, last = key.rpartition(" ")
    keys = {key: 0}
    if name and last in _LAST_WORD_DAYS:
        keys[name] = _LAST_WORD_DAYS[last]
    for meal in saved:
        days_ago = keys.get(meal_key(meal.name))
        if days_ago is not None:
            return _proposal(meal, (today - timedelta(days=days_ago)).isoformat())
    return None


def use_saved_meals(
    entries: list[ProposedEntry], saved: list[SavedMeal]
) -> list[ProposedEntry]:
    """Give each meal that has the name of a saved meal its saved calories.
    Calories that the user stated in the sentence stay."""
    by_key = {meal_key(meal.name): meal for meal in saved}
    result = []
    for entry in entries:
        meal = by_key.get(meal_key(entry.description or ""))
        stated = entry.calories is not None and not entry.calories_estimated
        if entry.kind == "meal" and meal and not stated:
            entry = _proposal(meal, entry.date)
        result.append(entry)
    return result
