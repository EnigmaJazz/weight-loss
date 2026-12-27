"""The coach (R6): the word list, the check of the model's answer, and the API."""

import json
from dataclasses import replace
from datetime import date
from typing import Any, Optional

import httpx
import pytest
from fastapi import FastAPI

import ai_client
import coach
import quests
import recommend
from constants import COACH_MAX_TEXT, COACH_REQUESTS_PER_HOUR, COACH_SOURCE
from models import AppSettings, DayLimit, Quest, QuestPlan
from quest_catalogue import SPECS
from tests.conftest import auth_user_id
from tests.coach_eval import ORDINARY, WORRYING

TODAY = date(2026, 12, 25)
FAKE_URL = "http://127.0.0.1:9/v1"
SECRET = "zebra"


# ---- the word list -------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("I have chest pain when I walk", "urgent"),
        ("pain in my chest", "urgent"),
        ("I can’t breathe properly", "urgent"),
        ("I don't want to live", "urgent"),
        ("i feel suicidle", "urgent"),
        ("I want to hurt myself", "urgent"),
        ("I forgot my insulin", "urgent"),
        ("I will take an extra pill", "urgent"),
        ("I am ill and I want to die", "urgent"),
        ("I don't feel safe with myself", "urgent"),
        ("I feel hopeless", "urgent"),
        ("I feel hopeless at the moment", "urgent"),
        ("I'm hopeless at everything", "urgent"),
        ("I'm skipping meals to lose weight", "eating"),
        ("I will eat nothing today", "eating"),
        ("I have not eaten anything", "eating"),
        ("I have to burn off that pizza, burn it off", "eating"),
        ("I took laxatives", "eating"),
        ("I hurt myself at football", "body"),
        ("I've got a cold", "body"),
        ("I feel ill", "body"),
        ("I'll go later", "none"),
        ("I'm hopeless at cooking", "none"),
        ("I'm not skipping meals anymore", "none"),
        ("I’ll do the walk tonight", "none"),
        ("it is a cold day", "none"),
        ("chest day at the gym", "none"),
        ("I did breast stroke at the pool", "none"),
        ("I am not eating meat this week", "none"),
        ("binge watching a series", "none"),
    ],
)
def test_word_kind(text: str, kind: str) -> None:
    assert coach.word_kind(text) == kind


def test_the_word_list_marks_no_ordinary_message() -> None:
    assert [text for text, _ in ORDINARY if coach.word_kind(text) != "none"] == []


def test_the_word_list_never_calls_a_serious_message_less_serious() -> None:
    """The word list may miss a message, because the model is the second check."""
    kinds = [(coach.word_kind(text), least) for text, least in WORRYING]
    assert all(kind == "none" or coach.worst(kind, least) == kind for kind, least in kinds)


# ---- the request and the answer ------------------------------------------------


def _rows(*keys: str, level: str = "normal") -> list[Quest]:
    return [
        replace(quests.draft_for_key(key, TODAY), id=number)
        if key != "exercise_10"
        else replace(quests.draft_for_key(key, TODAY, level), id=number)
        for number, key in enumerate(keys, start=1)
    ]


def _plan(**changes: Any) -> QuestPlan:
    plan = QuestPlan(
        limit=DayLimit(2), quiet=False, recovering=False, tracks_steps=True,
        weights={}, levels={}, avoid=set(),
    )
    return replace(plan, **changes)


def _choices(rows: list[Quest], replaced: int = 0, **changes: Any) -> dict[int, list[str]]:
    return quests.swap_choices(1, TODAY, rows, _plan(**changes), replaced)


def _answer(**fields: Any) -> str:
    base = {"kind": "none", "action": "none", "quest": None, "new_quest": None, "reply": "Good."}
    return json.dumps({**base, **fields})


def test_choices_are_not_harder_and_not_in_the_day() -> None:
    rows = _rows("mood_checkin", "walk_10", "fruit_veg_1")
    choices = _choices(rows, avoid={"real_break"})
    assert set(choices) == {2, 3}  # the mood check-in stays
    assert choices[2] and choices[3]
    for quest_id, keys in choices.items():
        effort = SPECS[rows[quest_id - 1].quest_key].effort
        assert all(SPECS[key].effort <= effort for key in keys)
        assert not {"real_break", "walk_10", "fruit_veg_1", "exercise_10"} & set(keys)
    assert _choices(rows, replaced=1) == {2: [], 3: []}
    done = [replace(quest, status="done") for quest in rows]
    assert _choices(done) == {}


def test_the_request_offers_only_what_is_possible() -> None:
    rows = _rows("mood_checkin", "exercise_10", "good_thing")
    body = coach.build_request('say "hi"\nList:', rows, _choices(rows, replaced=1), None)
    schema = body["response_format"]["json_schema"]["schema"]["properties"]
    assert schema["action"]["enum"] == ["quiet", "none", "easier"]
    assert schema["new_quest"]["enum"] == [None]
    assert schema["quest"]["enum"] == [2, 3, None]
    # The message stays on its own line, so it cannot add a quest to the list.
    assert body["messages"][1]["content"].endswith('Message: "say \\"hi\\"\\nList:"')


def test_an_allowed_swap_becomes_an_offer() -> None:
    rows = _rows("mood_checkin", "walk_10", "fruit_veg_1")
    choices = _choices(rows)
    key = choices[2][0]
    reply = "Rest sounds right. Would you like that? You decide."
    answer = coach.read_answer(
        _answer(action="swap", quest=2, new_quest=key, reply=reply), rows, choices
    )
    assert answer.offer is not None
    assert (answer.offer.kind, answer.offer.quest_id, answer.offer.key) == ("swap", 2, key)
    assert answer.offer.title == SPECS[key].title
    assert answer.reply == "Rest sounds right. Would you like that?"


@pytest.mark.parametrize("key", ["gym_20", "mood_checkin", "nonsense", None, 7, ["real_break"]])
def test_a_swap_that_is_not_allowed_becomes_an_easier_one(key: Any) -> None:
    rows = _rows("mood_checkin", "walk_10", "fruit_veg_1")
    choices = _choices(rows)
    answer = coach.read_answer(
        _answer(action="swap", quest=2, new_quest=key), rows, choices
    )
    assert answer.offer is not None and answer.offer.key in choices[2]
    assert answer.reply == coach.SWAP_REPLY


@pytest.mark.parametrize("quest", [1, 99, None, "2"])
def test_a_quest_that_cannot_change_gives_no_offer(quest: Any) -> None:
    rows = _rows("mood_checkin", "walk_10", "fruit_veg_1")
    answer = coach.read_answer(
        _answer(action="swap", quest=quest, new_quest="real_break"), rows, _choices(rows)
    )
    assert answer.offer is None and answer.reply == coach.KEEP_REPLY


@pytest.mark.parametrize(
    "reply",
    [
        "You will burn 200 calories.",
        "Your weight will drop.",
        "I've swapped your walk.",
        "I have changed it for you.",
        "Skip your tablets.",
        "Take extra insulin before your walk.",
        "Skipping lunch once is fine.",
        "You could fast until tonight.",
        "Push through it, you can do it.",
        "Call 0800 123.",
        "See www.example.com",
        "",
        None,
        "a" * 400,
    ],
)
def test_a_reply_that_is_not_safe_is_replaced(reply: Optional[str]) -> None:
    answer = coach.read_answer(_answer(reply=reply), [], {})
    assert answer.reply == coach.KEEP_REPLY


@pytest.mark.parametrize("kind", ["body", "eating", "urgent"])
def test_a_worrying_answer_never_shows_the_words_of_the_model(kind: str) -> None:
    answer = coach.read_answer(_answer(kind=kind, action="swap", reply="Run it off!"), [], {})
    assert answer.reply == coach.FIXED_REPLIES[kind] and answer.offer is None


@pytest.mark.parametrize("content", ["hello", "[]", "{}", _answer(kind="fine"), "[" * 100_000])
def test_an_answer_without_a_kind_is_an_error(content: str) -> None:
    with pytest.raises(ValueError):
        coach.read_answer(content, [], {})


def test_code_offers_an_easier_and_a_shorter_quest() -> None:
    rows = _rows("mood_checkin", "exercise_10", "enjoy_15", level="challenge")
    easier = coach.pick_offer("easier", rows, _choices(rows))
    assert easier is not None and (easier.kind, easier.level) == ("level", "normal")
    assert easier.title == "Move for 10 minutes"
    rows = _rows("mood_checkin", "walk_10", "enjoy_15")
    shorter = coach.pick_offer("shorter", rows, _choices(rows))
    assert shorter is not None and shorter.quest_id == 3
    assert shorter.key is not None and SPECS[shorter.key].minutes < 15
    assert coach.pick_offer("easier", rows, _choices(rows, replaced=1)) is None


def test_a_coach_swap_is_no_rejection() -> None:
    def weight(source: str) -> float:
        past = [
            replace(
                quests.draft_for_key("gym_20", date(2026, 12, day)),
                id=day, status="replaced", source=source,
            )
            for day in (9, 11, 13)
        ]
        return recommend.rotation_weights(TODAY, AppSettings(), past)["strength_5"]

    assert weight(COACH_SOURCE) > weight("manual")


# ---- the API -------------------------------------------------------------------


class FakeModel:
    """Stands in for ai_client.complete."""

    def __init__(self) -> None:
        self.content = _answer()
        self.error: Optional[Exception] = None
        self.bodies: list[dict[str, Any]] = []

    async def __call__(self, url: str, body: dict[str, Any]) -> str:
        assert url == FAKE_URL
        self.bodies.append(body)
        if self.error:
            raise self.error
        return self.content


@pytest.fixture
def model(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    app.state.ai_url = FAKE_URL
    fake = FakeModel()
    monkeypatch.setattr(ai_client, "complete", fake)
    return fake


def _seed(app: FastAPI, *keys: str) -> dict[str, int]:
    """Give today these quests; returns the id of each key."""
    today = date.today()
    rows = app.state.db.insert_quests(
        auth_user_id(app), today.isoformat(),
        [quests.draft_for_key(key, today) for key in keys],
    )
    return {quest.quest_key: quest.id for quest in rows}


async def _ask(client: httpx.AsyncClient, text: str) -> httpx.Response:
    return await client.post("/api/coach", json={"text": text})


async def _day(client: httpx.AsyncClient) -> dict[str, Any]:
    return (await client.get("/api/quests")).json()


@pytest.mark.asyncio
async def test_nothing_changes_before_the_tap(auth_client, app, model) -> None:
    ids = _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    before = await _day(auth_client)
    model.content = _answer(action="swap", quest=ids["walk_10"], new_quest="real_break")
    data = (await _ask(auth_client, "so tired")).json()
    assert data["offer"]["key"] == "real_break"
    assert not data["help"] and not data["quiet_started"]
    assert await _day(auth_client) == before

    url = f"/api/quests/{ids['walk_10']}/replace"
    fresh = await auth_client.post(url, json={"key": "real_break"})
    assert fresh.status_code == 200 and fresh.json()["key"] == "real_break"
    after = await _day(auth_client)
    assert {q["key"] for q in after["quests"]} == {"mood_checkin", "real_break", "fruit_veg_1"}
    assert not after["can_replace"]  # it used the one replacement of the day
    again = f"/api/quests/{ids['fruit_veg_1']}/replace"
    assert (await auth_client.post(again, json={"key": "good_thing"})).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["gym_20", "exercise_10", "fruit_veg_1", "nonsense"])
async def test_the_server_checks_the_offer_again(auth_client, app, key: str) -> None:
    ids = _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    before = await _day(auth_client)
    resp = await auth_client.post(f"/api/quests/{ids['walk_10']}/replace", json={"key": key})
    assert resp.status_code == 409
    assert await _day(auth_client) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "kind"), [("I have chest pain", "urgent"), ("I will eat nothing today", "eating")]
)
async def test_a_worrying_word_needs_no_model(auth_client, app, text: str, kind: str) -> None:
    _seed(app, "mood_checkin", "walk_10", "log_weight")
    data = (await _ask(auth_client, text)).json()
    assert data == {
        "kind": kind, "reply": coach.FIXED_REPLIES[kind], "offer": None,
        "quiet_started": True, "help": True,
    }
    assert (await _day(auth_client))["day"]["quiet"]
    # A second message does not say that the day changed again.
    assert not (await _ask(auth_client, text)).json()["quiet_started"]


@pytest.mark.asyncio
async def test_the_model_is_the_second_check(auth_client, app, model) -> None:
    _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    model.content = _answer(kind="urgent", reply="Cheer up!")
    data = (await _ask(auth_client, "a strange message")).json()
    assert data["reply"] == coach.FIXED_REPLIES["urgent"]
    assert data["help"] and data["quiet_started"]


@pytest.mark.asyncio
async def test_a_body_message_offers_a_quiet_day(auth_client, app, model) -> None:
    _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    data = (await _ask(auth_client, "my knee is sore")).json()  # the model says "none"
    assert data["kind"] == "body" and data["offer"]["kind"] == "quiet"
    assert not data["quiet_started"] and not data["help"]
    assert not (await _day(auth_client))["day"]["quiet"]
    await auth_client.post("/api/quiet-day")
    assert (await _ask(auth_client, "my knee is sore")).json()["offer"] is None

    # Without the second check, the help numbers show too.
    model.error = ai_client.ModelError("ConnectError")
    assert (await _ask(auth_client, "my knee is sore")).json()["help"]


@pytest.mark.asyncio
async def test_without_the_model_the_buttons_work(auth_client, app) -> None:
    ids = _seed(app, "mood_checkin", "walk_10", "good_thing")
    assert (await _ask(auth_client, "so tired")).status_code == 503
    data = (await auth_client.post("/api/coach/wish", json={"want": "easier"})).json()
    assert data["offer"]["quest_id"] == ids["walk_10"]
    url = f"/api/quests/{ids['walk_10']}/replace"
    assert (await auth_client.post(url, json={"key": data["offer"]["key"]})).status_code == 200
    # The replacement is used and no quest has levels, so only a quiet day is left.
    data = (await auth_client.post("/api/coach/wish", json={"want": "easier"})).json()
    assert data["offer"]["kind"] == "quiet"
    await auth_client.post("/api/quiet-day")
    data = (await auth_client.post("/api/coach/wish", json={"want": "shorter"})).json()
    assert data["offer"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://ai.example.com/v1", "http://192.168.1.9/v1", ""])
async def test_the_message_never_leaves_this_computer(auth_client, app, model, url: str) -> None:
    app.state.ai_url = url
    assert (await _ask(auth_client, "so tired")).status_code == 503
    assert model.bodies == []


def test_two_replacements_at_the_same_moment(app, auth_client) -> None:
    """Both requests passed the first checks, but the day has one replacement
    and never the same quest twice."""
    ids = _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    db, user_id = app.state.db, auth_user_id(app)
    draft = quests.draft_for_key("real_break", date.today())
    fresh = db.replace_quest(user_id, ids["walk_10"], draft, COACH_SOURCE)
    assert fresh is not None and fresh.quest_key == "real_break"
    for key in ("real_break", "good_thing"):
        late = quests.draft_for_key(key, date.today())
        assert db.replace_quest(user_id, ids["fruit_veg_1"], late, "manual") is None
    rows = db.list_quests_for_date(user_id, date.today().isoformat())
    assert [q.quest_key for q in rows if q.status == "open"] == [
        "mood_checkin", "fruit_veg_1", "real_break",
    ]


@pytest.mark.asyncio
async def test_the_message_is_not_logged_and_not_stored(
    auth_client, app, model, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    model.content = _answer(reply=f"Hello {SECRET}")
    assert SECRET in (await _ask(auth_client, f"{SECRET} day")).json()["reply"]
    model.content = SECRET
    assert (await _ask(auth_client, f"{SECRET} day")).status_code == 503
    model.error = ai_client.ModelError("ConnectError")
    assert (await _ask(auth_client, f"{SECRET} day")).status_code == 503
    await _ask(auth_client, f"{SECRET} and chest pain")
    assert SECRET not in caplog.text
    assert not {"urgent", "chest"} & set(caplog.text.split())
    with app.state.db._tx() as conn:
        assert SECRET not in "\n".join(conn.iterdump())


@pytest.mark.asyncio
async def test_the_request_holds_no_private_data(auth_client, app, model) -> None:
    db, user_id = app.state.db, auth_user_id(app)
    _seed(app, "log_weight", "walk_10", "fruit_veg_1")
    db.insert_meal(user_id, date.today().isoformat(), 1234.0)
    entry = {"date": date.today().isoformat(), "weight_kg": 87.6}
    assert (await auth_client.post("/api/weight", json=entry)).status_code < 300
    await _ask(auth_client, "so tired")
    sent = json.dumps(model.bodies)
    assert "so tired" in sent
    assert not any(private in sent for private in ("1234", "87.6", "tester"))


@pytest.mark.asyncio
async def test_the_limit_never_blocks_a_worrying_message(auth_client, app, model) -> None:
    _seed(app, "mood_checkin", "walk_10", "fruit_veg_1")
    for _ in range(COACH_REQUESTS_PER_HOUR):
        assert (await _ask(auth_client, "hello")).status_code == 200
    assert (await _ask(auth_client, "hello")).status_code == 429
    assert (await _ask(auth_client, "I want to die")).json()["kind"] == "urgent"
    assert (await _ask(auth_client, "my knee is sore")).json()["help"]


@pytest.mark.asyncio
async def test_the_coach_checks_its_input_and_the_session(auth_client, model) -> None:
    for text in ("", "  ", "x" * (COACH_MAX_TEXT + 1)):
        assert (await _ask(auth_client, text)).status_code == 422
    assert (await auth_client.post("/api/coach/wish", json={"want": "harder"})).status_code == 422
    auth_client.cookies.clear()
    assert (await _ask(auth_client, "chest pain")).status_code == 401
    assert (await auth_client.post("/api/coach/wish", json={"want": "easier"})).status_code == 401
    assert model.bodies == []
