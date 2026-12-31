"""The two readings of a recipe photo: the order and roles of the lines, the
comparison, and the whole reader with a fake OCR program and a fake model."""

import json
from pathlib import Path
from typing import Any, Optional

import pytest

import recipe_lines
import recipe_reader
from constants import RECIPE_CROP_LINES, RECIPE_MAX_LINES, RECIPE_MAX_SPLIT_WORDS
from ai_client import ModelError
from models import CheckedFood, CheckedText, LineCrop, Nutrients, PhotoFood, TextLine


def _line(text: str, x: int = 100, y: int = 0, high: int = 40) -> TextLine:
    return TextLine(text, [(x, y), (x + 300, y), (x + 300, y + high), (x, y + high)])


def _page(*texts: str) -> list[TextLine]:
    return [_line(text, y=60 * n) for n, text in enumerate(texts)]


def _roles(*roles: str) -> str:
    return json.dumps({str(n): role for n, role in enumerate(roles)})


# ---- the lines ---------------------------------------------------------------------


def test_the_lines_go_column_by_column() -> None:
    left = [_line(f"left {n}", 100 + 3 * n, 200 + 60 * n) for n in range(5)]
    right = [_line(f"right {n}", 900, 190 + 60 * n) for n in range(5)]
    title = _line("Chilli", 500, 20, 90)
    rows = [vars(line) for line in [*right, title, *left]]
    texts = [line.text for line in recipe_lines.read_lines(json.dumps(rows))]
    assert texts == ["Chilli", *(f"left {n}" for n in range(5)), *(f"right {n}" for n in range(5))]


def test_each_line_gets_one_role() -> None:
    lines = _page(
        "Chilli", "Serves 4", "500g beef", "very lean", "EASY", "1 onion", "Fry the beef.",
        "Heat until the sauce serves everyone well.",
    )
    parts = recipe_lines.read_roles(
        _roles("title", "servings", "ingredient", "ingredient+", "other", "ingredient", "step",
               "servings"),
        lines,
    )
    assert parts
    assert (parts.title, parts.servings, parts.calories) == ([0], [1], [])
    assert parts.ingredients == [[2, 3], [5]]
    assert parts.left_out == [4]  # between two ingredients, so it can be one


def test_a_page_without_a_recipe_gives_nothing() -> None:
    assert recipe_lines.read_roles(_roles("title", "other"), _page("News", "Rain")) is None


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"0": "chef"}', '{"0": []}', "[" * 100_000])
def test_roles_of_the_wrong_shape_are_an_error(content: str) -> None:
    with pytest.raises(ValueError):
        recipe_lines.read_roles(content, _page("Chilli"))


def test_a_page_with_too_many_lines_is_an_error() -> None:
    with pytest.raises(ValueError):
        recipe_lines.sort_request(_page(*["x"] * (RECIPE_MAX_LINES + 1)))


def test_facts_in_a_row_go_from_left_to_right() -> None:
    lines = [_line("kcal", 1270, 1047), _line("Calories 208", 988, 1054), _line("x", 100, 1300)]
    parts = recipe_lines.read_roles(_roles("calories", "calories", "calories"), lines)
    assert parts and parts.calories == [1, 0, 2]


# ---- the pictures --------------------------------------------------------------------


def test_one_picture_never_covers_two_columns() -> None:
    lines = _page(*["left"] * 3) + [_line("right", 900, 60 * n) for n in range(2)]
    crops = recipe_lines.plan_crops(lines, [[0, 1, 2, 3, 4], []])
    assert crops == [LineCrop(0, [0, 1, 2], True, True), LineCrop(0, [3, 4], True, True)]


def test_a_long_column_becomes_more_pictures() -> None:
    count = RECIPE_CROP_LINES + 2
    crops = recipe_lines.plan_crops(_page(*["x"] * count), [list(range(count))])
    assert [(len(c.lines), c.first, c.last) for c in crops] == [
        (RECIPE_CROP_LINES, True, False), (2, False, True),
    ]


def test_a_picture_that_the_model_cannot_read_is_divided() -> None:
    lines, crop = _page(*["1 onion"] * 9), LineCrop(1, [4, 5, 6, 7, 8], True, True)
    parts = [LineCrop(1, [4, 5], True, False), LineCrop(1, [6, 7, 8], False, True)]
    assert recipe_lines.halves(lines, crop, "1 onion [?] [?] 1 onion 1 onion 1 onion") == []
    assert recipe_lines.halves(lines, crop, "1 onion " * 4 + "[?] [?] [?]") == parts
    assert recipe_lines.halves(lines, crop, "1 onion") == parts  # it stopped after one line
    assert recipe_lines.halves(lines, parts[1], "") == []


# ---- the comparison --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("1¼ kg beef", "750 g beef"), ("2 tbsp oil", "2 tsp oil"),
        ("1½ tsp salt", "½ tsp salt"), ("10g salt", "100g salt"),
    ],
)
def test_a_different_amount_or_unit_is_a_question(first: str, second: str) -> None:
    assert recipe_lines.compare([first], second) == [CheckedText(second, first)]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("1¼kg beef", "1 1/4 kg beef"), ("I tbsp oil", "1 tbsp Oil"),
        ("I beef stock pot", "1 beef stock pot"),
        ("finely choped onion", "finely chopped onion"), ("2 tbsp puree", "2 tbsp pureee"),
    ],
)
def test_the_same_amount_in_another_form_is_no_question(first: str, second: str) -> None:
    assert recipe_lines.compare([first], second)[0].other is None


@pytest.mark.parametrize(
    ("printed", "fixed"),
    [
        ("11/4 tbsp oil", "1 1/4 tbsp oil"), ("50g (13/4oz) nuts", "50g (1 3/4oz) nuts"),
        ("21/3 cups milk", "2 1/3 cups milk"),
    ],
)
def test_a_joined_fraction_is_a_question_when_both_readers_agree(printed: str, fixed: str) -> None:
    assert recipe_lines.compare([printed], printed) == [CheckedText(fixed, printed)]


@pytest.mark.parametrize("text", ["1/4 tsp salt", "3/4 cup rice", "1 1/2 tbsp oil", "1¼ kg beef"])
def test_a_plain_fraction_is_no_question(text: str) -> None:
    assert recipe_lines.compare([text], text) == [CheckedText(text)]


def test_an_amount_that_one_reader_missed_goes_to_its_own_line() -> None:
    mint, chilli = recipe_lines.compare(
        ["1 tsp dried mint", "tsp chilli powder"], "1 tsp dried mint ¼ tsp chilli powder"
    )
    assert mint.text == "1 tsp dried mint"
    assert chilli == CheckedText("¼ tsp chilli powder", "tsp chilli powder")


def test_a_line_that_only_one_reader_saw_is_a_question() -> None:
    checked = recipe_lines.compare(["1 onion", "2 carrots"], "1 onion 300g chicken 2 carrots")
    assert "300g chicken" in " ".join(item.text for item in checked)
    assert any(item.other is not None for item in checked)
    checked = recipe_lines.compare(["1 onion", "300g chicken", "2 carrots"], "1 onion 2 carrots")
    assert checked[1] == CheckedText("300g chicken", "")


def test_text_that_the_model_cannot_read_keeps_the_first_reading() -> None:
    assert recipe_lines.compare(["2 tbsp oil"], "[?]") == [CheckedText("2 tbsp oil", "[?]")]
    assert recipe_lines.compare(["2 tbsp oil"], "") == [CheckedText("2 tbsp oil", "")]


def test_a_long_text_that_does_not_fit_makes_every_entry_a_question() -> None:
    entries = [f"{n}g flour" for n in range(20, 60)]
    checked = recipe_lines.compare(entries, "word " * (RECIPE_MAX_SPLIT_WORDS + 1))
    assert checked == [CheckedText(entry, "") for entry in entries]


def test_servings_and_calories() -> None:
    assert recipe_lines.servings_in("Serves 4-6") == 4
    assert recipe_lines.servings_in("Serves 0") is None
    assert recipe_lines.servings_in("none") is None
    assert recipe_lines.calories_in("PER SERVING: 208 KCAL /31G CARBS") == 208
    assert recipe_lines.calories_in("Calories 1,020") == 1020
    assert recipe_lines.calories_in("31g carbs") is None


# ---- the calories ------------------------------------------------------------------------


def _food(name: str, amount: Optional[str], grams: float, kcal: float) -> dict[str, Any]:
    return {"name": name, "amount": amount, "grams": grams, "kcal_per_100g": kcal}


def _by_line(*lines: list[dict[str, Any]]) -> str:
    """The model's answer: the foods of each line under its number."""
    return json.dumps({str(number): foods for number, foods in enumerate(lines)})


def test_both_readings_get_calories() -> None:
    checked = [CheckedText("2 tbsp oil", "2 tsp oil"), CheckedText("salt", ""), CheckedText("rice")]
    lines = recipe_lines.foods_request(checked)["messages"][1]["content"].splitlines()
    assert lines == ["0: 2 tbsp oil", "1: 2 tsp oil", "2: salt", "3: rice"]
    foods = [
        [_food("oil", "2 tbsp", 30, 900)], [_food("oil", "2 tsp", 10, 900)],
        [_food("salt", None, 5, 0)], [_food("rice", "x", -1, 130)],
    ]
    assert recipe_lines.weigh(checked, recipe_lines.read_foods(_by_line(*foods), checked)) == [
        CheckedFood("2 tbsp oil", "2 tsp oil", PhotoFood("oil", 30, 270), PhotoFood("oil", 10, 90), True),
        CheckedFood("salt", "", PhotoFood("salt", 0, 0)),
        CheckedFood("rice"),  # no usable number
    ]
    for wrong in (foods[:3], [*foods[:3], []]):
        with pytest.raises(ValueError):
            recipe_lines.read_foods(_by_line(*wrong), checked)


def test_a_line_with_two_foods_does_not_move_the_next_foods() -> None:
    checked = [CheckedText("salt and 1 tsp pepper"), CheckedText("60g cheese"), CheckedText("1 egg and x")]
    answer = _by_line(
        [_food("salt", None, 5, 0), _food("pepper", "1 tsp", 2, 250)],
        [_food("cheese", "60g", 60, 400)],
        [_food("egg", "1", 50, 130), _food("x", "1", -1, 100)],
    )
    assert recipe_lines.weigh(checked, recipe_lines.read_foods(answer, checked)) == [
        CheckedFood("salt and 1 tsp pepper", food=PhotoFood("salt, pepper", 2, 5)),
        CheckedFood("60g cheese", food=PhotoFood("cheese", 60, 240)),
        CheckedFood("1 egg and x"),  # a part has no usable number, so the line has none
    ]


@pytest.mark.parametrize(
    ("other", "kcal", "asks"),
    [
        ("2 tsp x", 10, True),
        ("2 tsp x", 30, False),  # the choice does not change the calories
        ("11/4 tsp x", 30, True),  # a joined fraction is always a question
        ("", 0, False),  # nothing to choose
        (None, 0, False),
    ],
)
def test_a_question_changes_the_calories(other: Optional[str], kcal: int, asks: bool) -> None:
    texts = ["2 tbsp x", *([other] if other else [])]
    foods = [_food("x", "2", grams, 100) for grams in (30, kcal)][:len(texts)]
    answer = _by_line(*([food] for food in foods))
    checked = [CheckedText("2 tbsp x", other)]
    (item,) = recipe_lines.weigh(checked, recipe_lines.read_foods(answer, checked))
    assert item.ask is asks


@pytest.mark.parametrize(
    ("text", "grams", "odd"),
    [
        ("1¼kg beef", 1250, False),
        ("1¼kg beef", 750, True),
        ("100 g oats", 10, True),
        ("1.5kg chicken", 1400, False),
        ("400g tin tomatoes", 240, False),  # without the liquid
        ("200-250g rice", 100, False),  # no single weight
        ("2 onions, about 70g each", 140, False),
        ("0g x", 5, True),
        ("1/0 kg x", 5, True),
        ("2 × 250 g packs of mince", 250, True),
        ("2 x 250g packs of mince", 500, False),
        ("salt", 5, False),
    ],
)
def test_a_weight_that_the_text_does_not_give_is_marked(text: str, grams: int, odd: bool) -> None:
    answer = _by_line([_food("x", "y", grams, 100)])
    checked = [CheckedText(text)]
    (item,) = recipe_lines.weigh(checked, recipe_lines.read_foods(answer, checked))
    assert item.check_weight is odd


@pytest.mark.parametrize(
    "entries",
    [
        ("1¼ tsp oil", "11/4 tsp oil"),
        ("11/4 tsp oil", "1¼ tsp oil"),
        ("1¼ tsp sugar", "11/4 tsp suugar"),
    ],
)
def test_a_joined_fraction_in_either_reading_is_a_question(entries: tuple[str, str]) -> None:
    (item,) = recipe_lines.compare([entries[0]], entries[1])
    assert item.other and "11/4" in item.other and "11/4" not in item.text


# ---- the nutrients ------------------------------------------------------------------------


def _label(protein: float = 10, **values: float) -> dict[str, float]:
    return {"protein": protein, "carbs": 20, "sugar": 5, "fat": 8, "saturates": 2,
            "fibre": 4, "salt": 1, **values}


def test_the_nutrients_go_to_the_food_of_their_line() -> None:
    checked = [CheckedText("salt and 1 tsp pepper"), CheckedText("50g x and 100g y")]
    foods = recipe_lines.read_foods(_by_line(
        [_food("salt", None, 5, 0), _food("pepper", "1 tsp", 2, 250)],
        [_food("x", "50g", 50, 100), _food("y", "100g", 100, 40)],
    ), checked)
    request = recipe_lines.nutrients_request(checked, foods)
    assert request and request["messages"][1]["content"].splitlines() == [
        "0: pepper, 250 kcal per 100 g (salt and 1 tsp pepper)",  # salt has no weight
        "1: x, 100 kcal per 100 g (50g x and 100g y)",
        "2: y, 40 kcal per 100 g (50g x and 100g y)",
    ]
    recipe_lines.add_nutrients(json.dumps({"0": _label(), "1": _label(), "2": _label(4)}), foods)
    first, second = recipe_lines.weigh(checked, foods)
    assert first.food and first.food.nutrients == Nutrients(0.2, 0.4, 0.1, 0.16, 0.04, 0.08, 0.02)
    assert second.food and second.food.nutrients == Nutrients(9, 30, 7.5, 12, 3, 6, 1.5)


def test_foods_without_a_weight_need_no_nutrients() -> None:
    checked = [CheckedText("salt")]
    foods = recipe_lines.read_foods(_by_line([_food("salt", None, 5, 0)]), checked)
    assert recipe_lines.nutrients_request(checked, foods) is None


@pytest.mark.parametrize(
    "wrong",
    [None, [], {}, _label(-1), _label(101), _label(fibre=float("nan")),
     {**_label(), "salt": "1"}],
)
def test_one_impossible_value_leaves_the_line_without_nutrients(wrong: Any) -> None:
    checked = [CheckedText("100g x and 100g y")]
    foods = recipe_lines.read_foods(
        _by_line([_food("x", "100g", 100, 90), _food("y", "100g", 100, 90)]), checked
    )
    recipe_lines.add_nutrients(json.dumps({"0": _label(), "1": wrong}), foods)
    (item,) = recipe_lines.weigh(checked, foods)
    assert item.food and (item.food.kcal, item.food.nutrients) == (180, None)


def test_a_part_is_never_more_than_its_whole() -> None:
    checked = [CheckedText("100g x")]
    foods = recipe_lines.read_foods(_by_line([_food("x", "100g", 100, 90)]), checked)
    recipe_lines.add_nutrients(json.dumps({"0": _label(sugar=30, saturates=9)}), foods)
    (item,) = recipe_lines.weigh(checked, foods)
    assert item.food and item.food.nutrients == Nutrients(10, 20, 20, 8, 8, 4, 1)


@pytest.mark.parametrize(
    ("kcal", "label", "expected"),
    [
        (770, _label(2, carbs=17, fat=0, fibre=2), 80),  # potatoes with one digit too many
        (82, _label(0, carbs=2, fat=0, fibre=0), 82),  # wine
        (300, _label(), 300),  # less than three times the nutrients
    ],
)
def test_nutrients_correct_calories_that_are_far_too_high(
    kcal: int, label: dict[str, float], expected: int
) -> None:
    checked = [CheckedText("100g x")]
    foods = recipe_lines.read_foods(_by_line([_food("x", "100g", 100, kcal)]), checked)
    recipe_lines.add_nutrients(json.dumps({"0": label}), foods)
    (item,) = recipe_lines.weigh(checked, foods)
    assert item.food and item.food.kcal == expected


def test_nutrients_that_do_not_explain_the_calories_are_not_used() -> None:
    checked = [CheckedText("100g x"), CheckedText("100g y")]
    foods = recipe_lines.read_foods(
        _by_line([_food("x", "1", 100, 400)], [_food("y", "1", 100, 100)]), checked
    )
    zero = dict.fromkeys(_label(), 0)
    recipe_lines.add_nutrients(json.dumps({"0": zero, "1": _label()}), foods)
    assert [i.food and i.food.nutrients for i in recipe_lines.weigh(checked, foods)] == [None, None]


def test_a_spice_without_nutrients_does_not_hide_the_others() -> None:
    checked = [CheckedText("100g x"), CheckedText("1 tsp y")]
    foods = recipe_lines.read_foods(
        _by_line([_food("x", "1", 100, 200)], [_food("y", "1", 2, 300)]), checked
    )
    recipe_lines.add_nutrients(json.dumps({"0": _label(), "1": None}), foods)
    _, spice = recipe_lines.weigh(checked, foods)
    assert spice.food and spice.food.nutrients == Nutrients(0, 0, 0, 0, 0, 0, 0)


def test_a_food_does_not_hold_more_than_its_weight() -> None:
    checked = [CheckedText("100g x")]
    foods = recipe_lines.read_foods(_by_line([_food("x", "100g", 100, 90)]), checked)
    recipe_lines.add_nutrients(json.dumps({"0": _label(80, carbs=80, fat=40)}), foods)
    (item,) = recipe_lines.weigh(checked, foods)
    assert item.food and item.food.nutrients == Nutrients(40, 40, 2.5, 20, 1, 2, 0.5)


# ---- the whole reader ---------------------------------------------------------------------

PAGE = [("CHILLI", "title"), ("Serves 4", "servings"), ("300 kcal", "calories"),
        ("11/4 kg beef", "ingredient"), ("2 tbsp oil", "ingredient"), ("Fry.", "step")]


def _program(folder: Path, script: str) -> str:
    """A program in the place of Python: arguments -I, the file, the command, the folder."""
    path = folder / "ocr"
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)
    return str(path)


def _ocr(folder: Path) -> str:
    rows = json.dumps([vars(line) for line in _page(*(text for text, _ in PAGE))])
    (folder / "lines.json").write_text(rows)
    return _program(folder, f"""
if [ "$3" = read ]; then echo "$4" > {folder}/used; cat {folder}/lines.json; exit; fi
cat > /dev/null; for n in 0 1 2; do echo jpeg > "$4/$n.jpg"; done""")


class FakeModel:
    """Answers each kind of request. ``copies`` are the second readings."""

    def __init__(self, *copies: str, broken: str = "") -> None:
        self.broken = broken
        self.copies = list(copies)
        self.asked: list[str] = []

    async def __call__(self, body: dict[str, Any]) -> str:
        kind = body["response_format"]["json_schema"]["name"]
        self.asked.append(kind)
        if kind == "roles":
            return _roles(*(role for _, role in PAGE))
        if kind == "copy":
            return json.dumps({"lines": [self.copies.pop(0)]})
        texts = body["messages"][1]["content"].splitlines()
        if kind == self.broken:
            raise ModelError("busy")
        if kind == "nutrients":
            return json.dumps({str(number): _label() for number in range(len(texts))})
        return _by_line(*([_food("x", "1", 100, 100)] for _ in texts))


@pytest.mark.asyncio
async def test_printed_calories_win_and_the_ingredients_give_nutrients(tmp_path: Path) -> None:
    model = FakeModel("300 kcal", "1 1/4 kg beef 2 tbsp oil", "Serves 4")
    result = await recipe_reader.read(_ocr(tmp_path), b"photo", model)
    assert result and (result.title, result.servings) == ("Chilli", 4)
    assert (result.printed_kcal, result.other_printed_kcal) == (300, None)
    assert model.asked == ["roles", "copy", "copy", "copy", "foods", "nutrients"]
    assert all(i.food and i.food.nutrients for i in result.ingredients) and result.ingredients
    assert not Path((tmp_path / "used").read_text().strip()).exists()  # the photo is gone
    model = FakeModel("800 kcal", "x", "Serves 4", broken="foods")
    result = await recipe_reader.read(_ocr(tmp_path), b"photo", model)
    assert result and (result.printed_kcal, result.other_printed_kcal) == (300, 800)
    assert result.ingredients == []  # the printed calories stay without them


@pytest.mark.asyncio
async def test_the_calories_stay_when_the_nutrients_fail(tmp_path: Path) -> None:
    model = FakeModel("1 1/4 kg beef 2 tbsp oil", "Serves 4", broken="nutrients")
    result = await recipe_reader.read(_ocr(tmp_path), b"photo", model, use_printed=False)
    assert result and [i.food for i in result.ingredients] == [PhotoFood("x", 100, 100)] * 2


@pytest.mark.asyncio
async def test_the_ingredients_are_read_two_times(tmp_path: Path) -> None:
    model = FakeModel("11/4 kg beef 2 tsp oil", "Serves 6")
    result = await recipe_reader.read(_ocr(tmp_path), b"photo", model, use_printed=False)
    assert result and (result.servings, result.other_servings) == (4, 6)
    assert [(i.text, i.other) for i in result.ingredients] == [
        ("1 1/4 kg beef", "11/4 kg beef"), ("2 tsp oil", "2 tbsp oil"),
    ]
    assert all(i.food and i.other_food for i in result.ingredients)


@pytest.mark.asyncio
async def test_a_photo_without_text_does_not_reach_the_model(tmp_path: Path) -> None:
    model = FakeModel()
    assert await recipe_reader.read(_program(tmp_path, "echo '[]'"), b"photo", model) is None
    assert model.asked == []


@pytest.mark.asyncio
async def test_a_program_that_fails_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for python in (_program(tmp_path, "echo secret; exit 3"), str(tmp_path / "missing")):
        with pytest.raises(recipe_reader.OcrError) as error:
            await recipe_reader.read(python, b"photo", FakeModel())
        assert "secret" not in str(error.value)
    monkeypatch.setattr(recipe_reader, "RECIPE_OCR_TIMEOUT_S", 0.1)
    with pytest.raises(recipe_reader.OcrError, match="time limit"):
        await recipe_reader.read(_program(tmp_path, "exec sleep 9"), b"photo", FakeModel())


SINGLE = json.dumps({
    "title": "Chilli", "servings": 4, "printed_kcal": None,
    "ingredients": [{"name": "beef", "amount": "1kg", "grams": 1000, "kcal_per_100g": 200}],
})


@pytest.mark.asyncio
async def test_the_single_reading_takes_over(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def single(body: dict[str, Any]) -> str:
        assert body["response_format"]["json_schema"]["name"] == "recipe"
        return SINGLE

    broken = _program(tmp_path, "echo secret; exit 3")
    for python in ("", str(tmp_path / "missing"), broken):
        result = await recipe_reader.read_or_once(python, b"photo", single)
        assert result and not result.read_twice
        assert result.ingredients == [CheckedFood("beef", food=PhotoFood("beef", 1000, 2000))]
    assert "exit status 3" in caplog.text and "secret" not in caplog.text


@pytest.mark.asyncio
async def test_two_readings_need_no_single_reading(tmp_path: Path) -> None:
    model = FakeModel("300 kcal", "1 1/4 kg beef 2 tbsp oil", "Serves 4")
    result = await recipe_reader.read_or_once(_ocr(tmp_path), b"photo", model)
    assert result and result.read_twice and "recipe" not in model.asked
