"""The weekly summary (R5): a few kind sentences about one week.

Pure, no I/O. Code calculates every number and writes it as a phrase, such as
"12 quests". The model writes a template with names such as {quests}, and never
a number. Code refuses a template that is not safe, and fills the names in when
the card opens, so the numbers are always the ones of now. Weight, food and mood
are never part of it."""

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Mapping, Optional

from constants import (
    SUMMARY_MAX_TEMPLATE,
    SUMMARY_MAX_TOKENS,
    SUMMARY_MIN_DAYS,
    SUMMARY_READY,
    SUMMARY_SHORT_SLEEP_MIN,
)
from models import SummaryFacts
from nl_log import json_object, json_request
from weekly import week_start

THIN_TEXT = (
    "There are only a few entries in this week, so the fox has no story yet. "
    "That is fine. Small steps count too."
)
SHORT_NIGHTS = "Your nights were short, so be gentle with yourself."
_CLOSINGS: tuple[str, ...] = (
    "Small steps, steady growth.",
    "The fox is proud of you.",
    "Every bit of it helps the island grow.",
    "Thank you for looking after yourself.",
)
_NAME = re.compile(r"\{([a-z_]+)\}")
_NUMBER = (
    r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|"
    r"(twen|thir|for|fif|six|seven|eigh|nine)ty|hundreds?|thousands?|dozens?|half|"
    r"twice|double|triple|first|second|third|percent|couple|daily|every ?day|each day|nightly|(each|every) night)\b"
)
_UNKIND = (
    r"\b(only|just|but|still|however|although|despite|should|must|need to|have to|fail\w*|"
    r"miss(ed|ing)?|lazy|guilt\w*|shame\w*|bad|poor\w*|unfortunately|sadly|try harder|"
    r"push (yourself|harder)|catch up|make up for)\b"
)
_COMPARE = (
    r"\b(more|less|fewer|better|best|worse|worst|most|than|improv\w*|increas\w*|"
    r"decreas\w*|record|again|usual|last week|previous|next week|under ?way|rest of (it|the|your))\b"
)
_OTHER_SUBJECT = (
    r"\b(weigh\w*|kilos?|pounds?|slim\w*|fat|body|diets?|calori\w*|food|meals?|eat\w*|ate|"
    r"moods?|depress\w*|anxi\w*|medic\w*|doctors?|ill(ness)?|health)\b"
)
_REFUSED = re.compile("|".join((_NUMBER, _UNKIND, _COMPARE, _OTHER_SUBJECT)), re.I)
# These words need a phrase about the same subject.
_NEEDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("sleep", re.compile(r"\b(sleep\w*|slept|nights?|rested)\b", re.I)),
    ("steps", re.compile(r"\b(steps|walk(ed|ing))\b", re.I)),
    ("exercise", re.compile(r"\b(exercis\w*|workouts?|training|active|moved|movement)\b", re.I)),
    ("good_days", re.compile(r"\bgood days\b", re.I)),
    ("quests", re.compile(r"\bquests?\b", re.I)),
)

_PROMPT = """You write in a wellness app, to the user, about the user's week. Write two or three
short, warm sentences in plain British English, as a friend would say them. 220 characters at
most. No poetry and no pictures. The week is over.

The input lists the names that you can use and the words that the app puts in place of each
name. Use two to four of them, each one time, in curly brackets, exactly as written. There are
no other names: not {user} and not {name}. The app puts the words in, so the sentence must read
well with them. Put no "a" before a name, and no "is" or "was" after it.

Good: "You had {good_days} and finished {quests}. You also fitted in {exercise}. Lovely work."
Good: "You finished {quests} and averaged {steps}. That is a week to be pleased with."

Never write a number or a number word. Never compare weeks in your own words. Never say that
something was too little. Give no advice and no warning. Say nothing about weight, food, mood or
health, or about a subject that is not in the list. Do not use "only", "just" or "but"."""


def summary_week(now: datetime) -> date:
    """The Monday of the week that the card tells about: this week from Sunday
    evening, and the week before until then."""
    monday = week_start(now.date())
    ready = now.weekday() == 6 and now.time() >= SUMMARY_READY
    return monday if ready else monday - timedelta(days=7)


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def phrases(facts: SummaryFacts) -> dict[str, str]:
    """What the summary may say, by name. Something that did not happen, or that
    could sound like blame, has no phrase."""
    found: dict[str, str] = {}
    if facts.good_days:
        found["good_days"] = _count(facts.good_days, "good day", "good days")
    if facts.done_quests:
        found["quests"] = _count(facts.done_quests, "quest", "quests")
    if not found:
        found["days"] = f"entries on {_count(facts.logged_days, 'day', 'days')}"
    if facts.exercise_min >= 5:
        found["exercise"] = f"{_count(facts.exercise_min, 'minute', 'minutes')} of exercise"
        extra = facts.exercise_min - facts.exercise_before
        if facts.exercise_before and extra >= 10:
            found["more_exercise"] = f"{extra} more minutes of exercise than the week before"
    if facts.steps:
        found["steps"] = f"about {round(facts.steps, -2):,} steps a day"
    if facts.sleep_min and facts.sleep_min >= SUMMARY_SHORT_SLEEP_MIN:
        hours, minutes = divmod(round(facts.sleep_min, -1), 60)
        rest = f" {minutes} minutes" if minutes else ""
        found["sleep"] = f"about {hours} hours{rest} of sleep a night"
    if facts.rest_days:
        found["rest_days"] = _count(facts.rest_days, "rest day", "rest days")
    return found


def is_thin(facts: SummaryFacts) -> bool:
    """True when the week has too few entries for a story."""
    return facts.logged_days < SUMMARY_MIN_DAYS


def fits(template: str, names: Mapping[str, str]) -> bool:
    """Whether the template is safe, and right for a week with these phrases."""
    used = _NAME.findall(template)
    words = _NAME.sub(" ", template)
    return (
        len(template) <= SUMMARY_MAX_TEMPLATE
        and len(used) == len(set(used)) >= min(2, len(names))
        and set(used) <= set(names)
        and not re.search(r"[{}<>*_#\n]|https?:", words)
        and not re.search(r"\b(a|an) \{|\} (is|are|was|were|has|have)\b", template, re.I)
        and not re.search(r"\} [A-Z]", template)  # a sentence without its full stop
        and not _REFUSED.search(words)
        and not any(name not in names and word.search(words) for name, word in _NEEDS)
    )


def _fixed_text(facts: SummaryFacts, names: Mapping[str, str]) -> str:
    listed = [text for name, text in names.items() if name != "more_exercise"]
    start = ", ".join(listed[:-1])
    joined = f"{start} and {listed[-1]}" if start else listed[-1]
    closing = _CLOSINGS[date.fromisoformat(facts.week).toordinal() // 7 % len(_CLOSINGS)]
    return f"Your week: {joined}. {closing}"


def summary_text(facts: SummaryFacts, template: Optional[str]) -> Optional[str]:
    """The text of the card, or None for a week without entries. ``template`` is
    the stored text of the model; the fixed text replaces one that does not fit."""
    if not facts.logged_days:
        return None
    if is_thin(facts):
        return THIN_TEXT
    names = phrases(facts)
    if template and fits(template, names):
        text = _NAME.sub(lambda match: names[match[1]], template)
        text = re.sub(r"(^|[.!] )([a-z])", lambda m: m[1] + m[2].upper(), text)
    else:
        text = _fixed_text(facts, names)
    if facts.sleep_min and facts.sleep_min < SUMMARY_SHORT_SLEEP_MIN:
        text = f"{text} {SHORT_NIGHTS}"
    return text


def build_request(facts: SummaryFacts) -> dict[str, Any]:
    """The chat request for a template."""
    week = date.fromisoformat(facts.week).toordinal() // 7
    names = phrases(facts)
    lines = [f'{{{name}}} becomes "{text}"' for name, text in names.items()]
    # Another start each week, so that two weeks do not sound the same.
    lines.append(f"Start with {{{list(names)[week % len(names)]}}}.")
    schema = json_object({"summary": {"type": "string"}})
    body = json_request(_PROMPT, "\n".join(lines), "summary", schema, SUMMARY_MAX_TOKENS)
    # Not 0: a second request after a refusal must be able to give a new text.
    return body | {"temperature": 0.7}


def read_template(content: str, names: Mapping[str, str]) -> str:
    """The template in the model's answer. ValueError when it is not usable."""
    answer = json.loads(content)
    template = answer.get("summary") if isinstance(answer, dict) else None
    if not isinstance(template, str) or not fits(template.strip(), names):
        raise ValueError("the summary is not usable")
    return template.strip()
