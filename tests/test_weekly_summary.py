"""The weekly summary (R5): numbers by code, sentences by the model."""

import json
from datetime import date, datetime

import pytest

import ai_client
import scheduler
import weekly_summary as ws
from models import SummaryFacts

MONDAY = date(2026, 12, 21)
SUNDAY_EVENING = datetime(2026, 12, 27, 18, 30)
FULL = SummaryFacts(
    week=MONDAY.isoformat(), logged_days=6, good_days=4, done_quests=12,
    exercise_min=95, exercise_before=60, rest_days=1, steps=6234, sleep_min=432,
)
GOOD = "You had {good_days} and finished {quests}. The island looks brighter for it."


# ---- pure ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "now, monday",
    [
        (datetime(2026, 12, 27, 18, 29), date(2026, 12, 14)),
        (datetime(2026, 12, 27, 18, 30), MONDAY),
        (datetime(2026, 12, 28, 0, 0), MONDAY),
        (datetime(2027, 1, 3, 12, 0), MONDAY),
    ],
)
def test_the_week_changes_on_sunday_evening(now, monday):
    assert ws.summary_week(now) == monday


def test_phrases_hold_the_numbers():
    assert ws.phrases(FULL) == {
        "good_days": "4 good days",
        "quests": "12 quests",
        "exercise": "95 minutes of exercise",
        "more_exercise": "35 more minutes of exercise than the week before",
        "steps": "about 6,200 steps a day",
        "sleep": "about 7 hours 10 minutes of sleep a night",
        "rest_days": "1 rest day",
    }


def test_less_exercise_is_never_compared():
    facts = SummaryFacts(week=FULL.week, logged_days=3, exercise_min=30, exercise_before=90)
    assert ws.phrases(facts) == {
        "days": "entries on 3 days", "exercise": "30 minutes of exercise",
    }


def test_a_short_night_gets_the_fixed_sentence_and_not_a_phrase():
    facts = SummaryFacts(week=FULL.week, logged_days=5, done_quests=3, sleep_min=310)
    assert "sleep" not in ws.phrases(facts)
    text = ws.summary_text(facts, "You finished {quests}.")
    assert text == f"You finished 3 quests. {ws.SHORT_NIGHTS}"
    assert ws.SHORT_NIGHTS in _text(facts)


def _text(facts, template=None):
    text = ws.summary_text(facts, template)
    assert text is not None
    return text


def test_the_model_text_gets_the_numbers_of_now():
    assert _text(FULL, GOOD).startswith("You had 4 good days and finished 12 quests.")


def test_without_a_text_the_fixed_one_lists_the_week():
    text = _text(FULL)
    assert text.startswith("Your week: 4 good days, 12 quests, 95 minutes of exercise")
    assert " and 1 rest day." in text


def test_a_text_that_no_longer_fits_gives_the_fixed_one():
    facts = SummaryFacts(week=FULL.week, logged_days=4, done_quests=5)
    assert ws.summary_text(facts, GOOD) == ws.summary_text(facts, None)


def test_a_thin_week_and_an_empty_week():
    assert ws.summary_text(SummaryFacts(week=FULL.week, logged_days=2), GOOD) == ws.THIN_TEXT
    assert ws.summary_text(SummaryFacts(week=FULL.week), None) is None


@pytest.mark.parametrize(
    "template",
    [
        "You had 4 good days and {quests}, {good_days}.",  # a digit
        "You had {good_days} and {quests}, twelve in all.",  # a number word
        "You had {good_days} and {weight}.",  # an unknown name
        "You had {good_days}.",  # one name only
        "You had {good_days}, {good_days} and {quests}.",  # a name two times
        "You only had {good_days} and {quests}.",  # blame
        "You had {good_days} and {quests}, better than before.",  # a comparison
        "You had {good_days} and {quests}, and your meals were great.",  # food
        "You had {good_days} and {quests}, and lost weight.",
        "You had {good_days} and {quests}. " + "Lovely. " * 60,  # too long
        "You had {good_days} and {quests}. {",
        "A {good_days} and {quests} week.",
        "{good_days} You finished {quests}.",
        "You had {good_days}, and {quests} were done.",
        "",
    ],
)
def test_a_bad_text_is_refused(template):
    assert not ws.fits(template, ws.phrases(FULL))


def test_a_subject_without_a_number_is_refused():
    facts = SummaryFacts(week=FULL.week, logged_days=4, done_quests=5, good_days=2)
    assert ws.fits(GOOD, ws.phrases(facts))
    assert not ws.fits(GOOD + " You slept well.", ws.phrases(facts))
    assert not ws.fits(GOOD + " Your exercise was great.", ws.phrases(facts))


def test_read_template():
    names = ws.phrases(FULL)
    assert ws.read_template(json.dumps({"summary": f" {GOOD}\n"}), names) == GOOD
    for bad in ("not json", "[]", "{}", '{"summary": 3}', '{"summary": "Hello"}'):
        with pytest.raises(ValueError):
            ws.read_template(bad, names)


# ---- facts, card and scheduler ---------------------------------------------------


def _log_week(db, user_id, days=(21, 22, 23)):
    for day in days:
        db.insert_exercise(user_id, f"2026-12-{day}", "walk", 20)


class FakeModel:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.bodies = []

    async def __call__(self, url, body):
        self.bodies.append(body)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return json.dumps({"summary": answer})


TEXT = "You made {days} and did {exercise}."


@pytest.fixture
def ready(app, monkeypatch):
    """A user with three days of entries, a phone and a model."""
    app.state.ai_url = "http://127.0.0.1:1/v1"
    db = app.state.db
    user = db.create_user("walker", "hash", "salt")
    _log_week(db, user.id)
    db.add_subscription(user.id, "https://push.example.com/1", "p", "a")
    sent = []

    async def fake_send(_db, user_id, _subs, title, body, _vapid, notif_type="test"):
        sent.append((user_id, notif_type, title, body))

    monkeypatch.setattr(scheduler.notifications, "send_to_user", fake_send)
    return app, db, user, sent


def test_facts_count_only_this_user_and_this_week(app):
    db = app.state.db
    user, other = db.create_user("one", "h", "salt"), db.create_user("two", "h", "salt")
    _log_week(db, user.id)
    db.insert_exercise(user.id, "2026-12-20", "run", 45)
    db.insert_exercise(user.id, "2026-12-28", "run", 99)
    _log_week(db, other.id, (21, 22, 23, 24))
    db.add_rest_day(user.id, date(2026, 12, 24))
    with db._tx() as conn:
        for day, steps in ((21, 5000), (22, 6000), (23, 7000), (27, 90)):
            conn.execute(
                "INSERT INTO health_samples (user_id, kind, start_s, end_s, date, value)"
                " VALUES (?, 'steps', ?, ?, ?, ?)",
                (user.id, day, day + 1, f"2026-12-{day}", steps),
            )
    facts = db.weekly_summary_facts(user.id, MONDAY, date(2026, 12, 27))
    assert (facts.logged_days, facts.exercise_min, facts.exercise_before) == (3, 60, 45)
    assert (facts.rest_days, facts.steps, facts.sleep_min) == (1, 6000, None)
    # The day is over on Monday, so its steps count.
    assert db.weekly_summary_facts(user.id, MONDAY, date(2026, 12, 28)).steps == 4522


def test_a_night_that_the_watch_recorded_in_part_does_not_count(app):
    db = app.state.db
    user = db.create_user("one", "h", "salt")
    nights = [(21, 59), (22, 50), (23, 179), (24, 420), (25, 440)]

    def add(rows):
        with db._tx() as conn:
            conn.executemany(
                "INSERT INTO health_samples (user_id, kind, start_s, end_s, date, value)"
                " VALUES (?, 'sleep', ?, ?, ?, ?)",
                [(user.id, day, day + 1, f"2026-12-{day}", value) for day, value in rows],
            )

    add(nights)
    assert db.weekly_summary_facts(user.id, MONDAY, date(2026, 12, 28)).sleep_min is None
    add([(26, 400)])
    assert db.weekly_summary_facts(user.id, MONDAY, date(2026, 12, 28)).sleep_min == 420


@pytest.mark.asyncio
async def test_sunday_writes_the_text_and_sends_one_message(ready, monkeypatch):
    app, db, user, sent = ready
    model = FakeModel(TEXT)
    monkeypatch.setattr(ai_client, "complete", model)
    await scheduler.write_summaries(app.state, SUNDAY_EVENING.replace(minute=29))
    assert not model.bodies and not sent
    await scheduler.write_summaries(app.state, SUNDAY_EVENING)
    await scheduler.write_summaries(app.state, SUNDAY_EVENING.replace(hour=20))
    assert len(model.bodies) == 1
    assert db.get_weekly_summary(user.id, MONDAY) == TEXT
    assert [(row[0], row[1]) for row in sent] == [(user.id, "summary")]
    assert not any(char.isdigit() for char in sent[0][2] + sent[0][3])
    # Monday: the text still fits, so nothing happens.
    await scheduler.write_summaries(app.state, datetime(2026, 12, 28, 9, 0))
    assert len(model.bodies) == 1 and len(sent) == 1


@pytest.mark.asyncio
async def test_two_refusals_store_nothing_and_monday_tries_again(ready, monkeypatch):
    app, db, user, sent = ready
    model = FakeModel("You did 9 things.", ai_client.ModelError("no"), TEXT)
    monkeypatch.setattr(ai_client, "complete", model)
    await scheduler.write_summaries(app.state, SUNDAY_EVENING)
    assert db.get_weekly_summary(user.id, MONDAY) is None
    assert len(sent) == 1  # the card has the fixed text
    await scheduler.write_summaries(app.state, datetime(2026, 12, 28, 0, 5))
    assert db.get_weekly_summary(user.id, MONDAY) == TEXT
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_no_message_when_it_is_off_or_the_week_is_thin(ready, monkeypatch):
    app, db, user, sent = ready
    db.update_settings(user.id, {"summary_push": False})
    thin = db.create_user("thin", "hash", "salt")
    _log_week(db, thin.id, (21,))
    db.add_subscription(thin.id, "https://push.example.com/2", "p", "a")
    model = FakeModel(TEXT)
    monkeypatch.setattr(ai_client, "complete", model)
    await scheduler.write_summaries(app.state, SUNDAY_EVENING)
    assert len(model.bodies) == 1 and not sent
    assert db.get_weekly_summary(user.id, MONDAY) == TEXT


@pytest.mark.asyncio
async def test_without_a_model_the_message_still_goes(ready):
    app, db, user, sent = ready
    app.state.ai_url = ""
    await scheduler.write_summaries(app.state, SUNDAY_EVENING)
    assert len(sent) == 1 and db.get_weekly_summary(user.id, MONDAY) is None


@pytest.mark.asyncio
async def test_the_card(auth_client, client, app, monkeypatch):
    import routes

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 27, 19, 0, tzinfo=tz)

    db = app.state.db
    user = db.get_user_by_username("tester")
    monkeypatch.setattr(routes, "datetime", Clock)
    assert (await auth_client.get("/api/weekly-summary")).json() == {"summary": None}
    _log_week(db, user.id)
    db.save_weekly_summary(user.id, MONDAY, TEXT)
    assert (await auth_client.get("/api/weekly-summary")).json() == {
        "summary": {
            "week_start": "2026-12-21", "text": "You made entries on 3 days and did 60 minutes of exercise.",
        }
    }
    db.delete_user(user.id)
    assert db.get_weekly_summary(user.id, MONDAY) is None


@pytest.mark.asyncio
async def test_the_card_needs_a_session(client):
    assert (await client.get("/api/weekly-summary")).status_code == 401


@pytest.mark.asyncio
async def test_the_box_is_on_until_the_user_turns_it_off(auth_client):
    assert (await auth_client.get("/api/settings")).json()["summary_push"] is True
    reply = await auth_client.put("/api/settings", json={"summary_push": False})
    assert reply.json()["summary_push"] is False
    assert (await auth_client.put("/api/settings", json={"summary_push": None})).json()[
        "summary_push"
    ] is True
