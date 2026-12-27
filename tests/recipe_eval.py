"""Check the two readings of recipe photos against real photos and the real model.
pytest does not run it.

    .venv/bin/python -m tests.recipe_eval http://127.0.0.1:18600/v1 key.json single

"single" also asks the single reading (recipe.py), to compare the calories.

Run it after a change of the model, of recipe_ocr.py or of a request in
recipe_lines.py. ``key.json`` is a list with one object for each photo: photo
(path of a JPEG as the app sends it), servings, kcal (printed for one portion,
or null) and ingredients (the exact lines). It is not in the repository, because
the pages are from books. Both readers get the photo, and neither may use the
printed calories for its estimate.

Targets: no ingredient is missing, no wrong amount without a question, a usual
time of 60 s or less and never more than 90 s, and a calorie error that is not
worse than that of the single reading (recipe.py).
"""

import asyncio
import json
import logging
import statistics
import sys
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Optional

import ai_client
import recipe
import recipe_lines
import recipe_reader
from constants import RECIPE_OCR_PYTHON, get_logger
from models import CheckedRecipe, PhotoFood

logger = get_logger("recipe_eval")
logging.getLogger("httpx").setLevel(logging.WARNING)


def _plain(text: str) -> str:
    return "".join(piece for piece, _ in recipe_lines._words(text.replace("’", "'")))


def _faults(result: Optional[CheckedRecipe], truth: list[str]) -> tuple[int, list[str]]:
    """How many differences are a question, and the text of the silent ones."""
    found = result.ingredients if result else []
    asked, silent = 0, []
    matcher = SequenceMatcher(
        None, [_plain(t) for t in truth], [_plain(i.text) for i in found], False
    )
    for operation, a0, a1, b0, b1 in matcher.get_opcodes():
        if operation == "equal":
            continue
        got = found[b0:b1]
        # What the screen shows: a question, or a note for a text that was seen once.
        if len(got) == a1 - a0 and all(item.ask or item.other == "" for item in got):
            asked += len(got)
        else:
            silent.append(f"{truth[a0:a1]} -> {[(i.text, i.other) for i in got]}")
    return asked, silent


def _error(kcal: int, servings: Optional[int], printed: Optional[float]) -> Optional[float]:
    if not printed or not servings or not kcal:
        return None
    return abs(kcal / servings - printed) / printed


class Clock:
    """The model for one photo. It takes one request at a time, so the time of a
    photo does not include the wait for another photo."""

    def __init__(self, url: str, lock: asyncio.Lock) -> None:
        self.url, self.lock = url, lock
        self.waited = 0.0
        self.answers: dict[str, str] = {}

    async def ask(self, body: dict[str, Any]) -> str:
        key = json.dumps(body)
        if key not in self.answers:
            asked = time.monotonic()
            async with self.lock:
                self.waited += time.monotonic() - asked
                self.answers[key] = await ai_client.complete(self.url, body)
        return self.answers[key]


@dataclass
class Score:
    seconds: list[float] = field(default_factory=list)
    silent: int = 0
    faults: int = 0
    errors: dict[str, list[float]] = field(default_factory=dict)


async def check(page: dict[str, Any], clock: Clock, score: Score, single: bool) -> None:
    photo = Path(page["photo"]).read_bytes()
    report = [f"== {Path(page['photo']).name}"]
    started = time.monotonic()
    try:
        result = await recipe_reader.read(
            RECIPE_OCR_PYTHON, photo, clock.ask, use_printed=False
        )
        score.seconds.append(time.monotonic() - started - clock.waited)
        printed = await recipe_reader.read(RECIPE_OCR_PYTHON, photo, clock.ask)
    except (recipe_reader.OcrError, ai_client.ModelError, ValueError) as exc:
        score.faults += 1
        logger.info("%s FAULT %s %s", report[0], type(exc).__name__, exc)
        return
    if result is None:
        score.faults += 1
        logger.info("%s FAULT no recipe", report[0])
        return
    asked, silent = _faults(result, page["ingredients"])
    score.silent += len(silent)
    questions = [item for item in result.ingredients if item.other is not None]
    report.append(
        f"{score.seconds[-1]:.0f} s, {len(result.ingredients)} of {len(page['ingredients'])}"
        f" ingredients, {len(questions)} questions, {asked} faults with a question;"
        f" serves {result.servings}/{result.other_servings} (key {page['servings']})"
    )
    if printed:
        report.append(
            f"printed {printed.printed_kcal}/{printed.other_printed_kcal} (key {page['kcal']})"
        )
    report += [f"SILENT {fault}" for fault in silent]
    report += [f"? {item.text} | {item.other}" for item in questions]
    report += [f"not used: {text}" for text in result.left_out]
    both: dict[str, list[Optional[PhotoFood]]] = {
        "two readings": [item.food for item in result.ingredients]
    }
    if single:
        reading = recipe.read_answer(await clock.ask(recipe.build_request(photo)))
        both["one reading"] = list(reading.ingredients) if reading else []
    for reader, foods in both.items():
        total = sum(food.kcal for food in foods if food)
        error = _error(total, page["servings"], page["kcal"])
        if error is not None:
            score.errors.setdefault(reader, []).append(error)
            report.append(f"{reader}: {total / page['servings']:.0f} kcal, error {error:.0%}")
    logger.info("%s", "\n   ".join(report))


async def main(url: str, key: Path, single: bool) -> None:
    lock, two, score = asyncio.Lock(), asyncio.Semaphore(2), Score()

    async def one(page: dict[str, Any]) -> None:
        async with two:  # one photo in the OCR program while the model reads another
            await check(page, Clock(url, lock), score, single)

    await asyncio.gather(*(one(page) for page in json.loads(key.read_text())))
    logger.info(
        "faults: %s, silent: %s, time: median %.0f s, longest %.0f s", score.faults,
        score.silent, statistics.median(score.seconds), max(score.seconds),
    )
    for reader, values in score.errors.items():
        logger.info("%s: median error %.0f%%, within 20%%: %s of %s", reader,
                    100 * statistics.median(values), sum(v <= 0.2 for v in values), len(values))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], Path(sys.argv[2]), "single" in sys.argv[3:]))
