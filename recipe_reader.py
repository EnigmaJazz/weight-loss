"""Read a recipe photo two times: the steps of recipe_lines.py in order.

recipe_ocr.py runs as a separate program and the caller gives the function that
asks the model. The photo is only in a temporary folder, and this module never
logs what is in it."""

import asyncio
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any, Optional

import recipe_lines
from constants import BASE_DIR, RECIPE_OCR_TIMEOUT_S, SAVED_MEAL_NAME_MAX
from models import CheckedRecipe, LineCrop, TextLine

Ask = Callable[[dict[str, Any]], Awaitable[str]]


class OcrError(Exception):
    """The program found no lines. The message never holds text of the photo."""


async def _run_ocr(python: str, command: str, folder: Path, order: str = "") -> str:
    try:
        process = await asyncio.create_subprocess_exec(
            python, "-I", str(BASE_DIR / "recipe_ocr.py"), command, str(folder),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise OcrError(type(exc).__name__) from exc
    try:
        async with asyncio.timeout(RECIPE_OCR_TIMEOUT_S):
            output, _ = await process.communicate(order.encode())
    except TimeoutError as exc:
        raise OcrError("time limit") from exc
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode:
        raise OcrError(f"exit status {process.returncode}")
    return output.decode("utf-8", "replace")


async def _copy(
    python: str, folder: Path, ask: Ask, lines: Sequence[TextLine], crops: Sequence[LineCrop]
) -> list[str]:
    """The model's reading of each picture in ``crops``."""
    if not crops:
        return []
    await _run_ocr(python, "crop", folder, recipe_lines.crop_order(lines, crops))
    texts = []
    for number in range(len(crops)):
        picture = await asyncio.to_thread((folder / f"{number}.jpg").read_bytes)
        texts.append(recipe_lines.read_copy(await ask(recipe_lines.copy_request(picture))))
    return texts


async def _read_again(
    python: str, folder: Path, ask: Ask, lines: Sequence[TextLine],
    blocks: Sequence[Sequence[int]],
) -> list[str]:
    """The second reading of each block of lines."""
    crops = recipe_lines.plan_crops(lines, blocks)
    texts = await _copy(python, folder, ask, lines, crops)
    for number, crop in enumerate(crops):
        smaller = recipe_lines.halves(lines, crop, texts[number])
        again = " ".join(await _copy(python, folder, ask, lines, smaller))
        if smaller and recipe_lines.unread(lines, crop, again) < recipe_lines.unread(
            lines, crop, texts[number]
        ):
            texts[number] = again
    return [
        " ".join(text for text, crop in zip(texts, crops) if crop.block == number)
        for number in range(len(blocks))
    ]


async def read(
    python: str, photo: bytes, ask: Ask, *, use_printed: bool = True
) -> Optional[CheckedRecipe]:
    """The recipe in ``photo``, or None if it shows none. Printed calories need
    no ingredients; ``use_printed`` False ignores them, for a test."""
    with tempfile.TemporaryDirectory(prefix="recipe-") as name:
        folder = Path(name)
        await asyncio.to_thread((folder / "photo.jpg").write_bytes, photo)
        lines = recipe_lines.read_lines(await _run_ocr(python, "read", folder))
        if not lines:
            return None
        parts = recipe_lines.read_roles(await ask(recipe_lines.sort_request(lines)), lines)
        if parts is None:
            return None
        title = recipe_lines.joined(lines, parts.title)
        result = CheckedRecipe(
            (title.capitalize() if title.isupper() else title)[:SAVED_MEAL_NAME_MAX].strip()
        )
        servings = recipe_lines.joined(lines, parts.servings)
        result.servings = recipe_lines.servings_in(servings)
        if use_printed:
            calories = recipe_lines.joined(lines, parts.calories)
            result.printed_kcal = recipe_lines.calories_in(calories)
        if result.printed_kcal:
            (again,) = await _read_again(python, folder, ask, lines, [parts.calories])
            second = recipe_lines.calories_in(again)
            if second != result.printed_kcal:
                result.other_printed_kcal = second or 0
            return result
        if not parts.ingredients:
            return None
        listed = [n for entry in parts.ingredients for n in entry]
        copied, again = await _read_again(python, folder, ask, lines, [listed, parts.servings])
    second = recipe_lines.servings_in(again)
    if second != result.servings:
        result.other_servings = second or 0
    entries = [recipe_lines.joined(lines, entry) for entry in parts.ingredients]
    checked = await asyncio.to_thread(recipe_lines.compare, entries, copied)
    result.left_out = [lines[n].text for n in parts.left_out]
    answer = await ask(recipe_lines.foods_request(checked))
    result.ingredients = recipe_lines.read_foods(answer, checked)
    return result
