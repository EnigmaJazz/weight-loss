"""HTTP API routes for the weight-loss tracker."""

import asyncio
import base64
import hmac
import json
import re
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any, Literal, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.datastructures import State
from pydantic import (
    BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator,
)

from py_vapid import Vapid

import ai_client
import mailer
from auth import (
    generate_friend_code,
    generate_import_key,
    generate_password_salt,
    generate_reset_token,
    generate_session_token,
    hash_friend_code,
    hash_import_key,
    hash_password,
    hash_reset_token,
    hash_session_token,
    verify_password,
)
from constants import (
    ACCENT_COLORS,
    ACHIEVEMENTS,
    ACTIVITY_LEVELS,
    COACH_MAX_TEXT,
    COACH_SOURCE,
    COACH_TIMEOUT_S,
    COLLECTIBLE_CATALOG,
    DAILY_PLANT_SPOTS,
    EASED_SOURCE,
    EXERCISE_TYPES,
    FRIEND_CODE_HOURS,
    FRIENDS_MAX,
    HABIT_TYPES,
    IMPORT_CHART_DAYS,
    IMPORT_MAX_BODY_BYTES,
    INVITE_CODE,
    MEAL_DESCRIPTION_MAX,
    MEAL_SHARES_PER_DAY,
    NL_MAX_KCAL,
    PACKET_MAX_AMOUNT,
    NL_MAX_TEXT,
    DICTATION_MAX_BYTES,
    DICTATION_TIMEOUT_S,
    NL_TIMEOUT_S,
    NOTIFICATION_TYPES,
    PRIMARY_GOALS,
    PUBLIC_URL,
    PHOTO_MAX_BYTES,
    PHOTO_TIMEOUT_S,
    PLATE_MAX_GRAMS,
    QUIET_SOURCE,
    RECIPE_PHOTO_MAX_BYTES,
    RECIPE_PHOTO_MAX_SIDE,
    RECOMMEND_HISTORY_DAYS,
    RESET_TOKEN_EXPIRY_SECONDS,
    REST_DAYS_PER_SPAN,
    REST_MAX_DAYS_AHEAD,
    REST_SPAN_DAYS,
    RETURN_DAYS,
    SAVED_MEAL_NAME_MAX,
    SAVED_MEALS_MAX,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_PATH,
    SESSION_COOKIE_SAMESITE,
    SESSION_COOKIE_SECURE,
    SESSION_EXPIRY_SECONDS,
    TEST_NOTIFICATION_BODY,
    TEST_NOTIFICATION_TITLE,
    get_logger,
)
from database import (
    Database,
    DuplicateDateError,
    DuplicateEmailError,
    DuplicateUsernameError,
    run_db,
)
from models import (
    AppSettings,
    CoachAnswer,
    CoachOffer,
    ExerciseEntry,
    HabitEntry,
    HealthImport,
    MealEntry,
    MoodEntry,
    Nutrients,
    Quest,
    QuestPlan,
    RecipeJob,
    ShopItem,
    User,
    WeightEntry,
    XpState,
)
import achievements
import coach
import collectibles
import day_limit
import health_import
import dictation
import friends
import momentum
import nl_log
import notifications
import packet_list
import packets
import plate
import quests
import recipe
import recipe_reader
import recommend
import records
import rest
import saved_meals
import shop
import valley
import weather
import weekly_summary
import xp
from messages import RECIPE_MESSAGES
from quest_catalogue import DEFAULT_QUEST_LEVEL, QUEST_LEVELS
from rewards import (
    compute_baseline,
    compute_current,
    compute_lost,
    newly_earned_checkpoints,
    remaining_to_target,
    reward_state,
)
from streaks import streak_state
from throttle import account_key, address_key
from units import (
    calculate_bmi,
    classify_bmi,
    healthy_weight_range,
    resolve_target_kg,
    weight_display,
)

router = APIRouter()
logger = get_logger("routes")


async def get_db(request: Request) -> Database:
    return request.app.state.db


async def require_user(
    request: Request, db: Database = Depends(get_db)
) -> User:
    """Resolve the session cookie to a User, or raise 401.

    Missing, unknown, and expired sessions are all treated identically:
    401, never 403, so no information about session state leaks.
    """
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="not authenticated")
    user = await run_db(db.get_user_by_session, hash_session_token(token))
    if user is None:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user


def _import_key_hash(request: Request) -> Optional[str]:
    """The hash of the bearer key in the request, or None without one."""
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not key.strip():
        return None
    return hash_import_key(key.strip())


async def require_import_user(
    request: Request, db: Database = Depends(get_db)
) -> User:
    """Resolve ``Authorization: Bearer <import key>`` to its owner, or raise
    401. The key opens only the import endpoint, never the rest of the API."""
    key_hash = _import_key_hash(request)
    user = await run_db(db.get_user_by_import_key, key_hash) if key_hash else None
    if user is None:
        raise HTTPException(status_code=401, detail="invalid import key")
    return user


async def _celebrate_if_earned(
    db: Database,
    vapid: Vapid,
    user_id: int,
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
) -> int:
    """Fire one checkpoint celebration push when new percents were earned.

    Diff = newly-earned percents (after − before by checkpoint_percent). When
    non-empty, send ONE batched push naming the TOP percent, but only to the
    user's own subscriptions. Returns the successful-send count (0 when nothing
    was newly earned or the user has no subscriptions)."""
    diff = newly_earned_checkpoints(before, after)
    if not diff:
        return 0
    top = max(r["checkpoint_percent"] for r in diff)
    subs = await run_db(db.list_subscriptions, user_id)
    if not subs:
        return 0
    return await notifications.send_celebration(db, user_id, subs, top, vapid)


# ---- authentication ----------------------------------------------------

# Basic email format check shared by every validator that accepts an email:
# local@domain.tld with no spaces. Normalization (strip + lowercase) happens
# here too so storage, lookup, and the client mirror the username pattern.
_EMAIL_MAX_LENGTH = 254
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _valid_email(value: str) -> str:
    normalized = value.strip().lower()
    if len(normalized) > _EMAIL_MAX_LENGTH or not _EMAIL_RE.match(normalized):
        raise ValueError("email must be a valid address")
    return normalized


def _valid_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("password must be at least 8 characters")
    return value


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str
    email: str
    invite_code: str = ""

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not (3 <= len(normalized) <= 32):
            raise ValueError("username must be 3-32 characters")
        if any(ch.isspace() for ch in normalized):
            raise ValueError("username must not contain whitespace")
        return normalized

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _valid_password(value)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _valid_email(value)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class EmailIn(BaseModel):
    """Body for PUT /api/auth/me — set or update the account email."""

    model_config = ConfigDict(extra="forbid")

    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _valid_email(value)


class ForgotPasswordIn(BaseModel):
    """Body for POST /api/auth/forgot-password — an account email."""

    model_config = ConfigDict(extra="forbid")

    email: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _valid_email(value)


class ResetPasswordIn(BaseModel):
    """Body for POST /api/auth/reset-password — a one-time token + new password."""

    model_config = ConfigDict(extra="forbid")

    token: str
    password: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _valid_password(value)


class ChangePasswordIn(BaseModel):
    """Body for PUT /api/auth/password — the current password + a new one."""

    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return _valid_password(value)


class DeleteAccountIn(BaseModel):
    """Body for POST /api/auth/delete-account."""

    model_config = ConfigDict(extra="forbid")

    password: str


class FriendCodeIn(BaseModel):
    """Body for POST /api/friends and /api/friends/check."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(max_length=40)


class FriendChoicesIn(BaseModel):
    """Body for PUT /api/friends/{id}; a missing field keeps its value."""

    model_config = ConfigDict(extra="forbid")

    share_activity: Optional[bool] = None
    paused: Optional[bool] = None
    cheer_push: Optional[bool] = None


class MealShareIn(BaseModel):
    """Body for POST /api/friends/{id}/meal. ``portions`` is the number that the
    user ate, so that the friend gets the calories of one portion."""

    model_config = ConfigDict(extra="forbid")

    meal_id: int = Field(ge=1, lt=2**63)
    portions: float = Field(default=1, ge=0.1, le=20)


class CheerIn(BaseModel):
    """Body for POST /api/friends/{id}/cheer: a key of the fixed list."""

    model_config = ConfigDict(extra="forbid")

    key: str

    @field_validator("key")
    @classmethod
    def validate_key(cls, value: str) -> str:
        if value not in friends.CHEERS:
            raise ValueError("unknown cheer")
        return value


# ---- request bodies -----------------------------------------------------


def _valid_date(value: str) -> str:
    from datetime import date

    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("date must be in YYYY-MM-DD format") from exc
    return value


def _valid_time(value: Optional[str]) -> Optional[str]:
    """Validate a notification schedule time.

    Accepts strict "HH:MM" for enabled schedules, "" as the disabled
    sentinel (persisted unchanged), and None (JSON null) as the
    restore-default operation that removes the override.
    """
    if not value:
        return value
    parts = value.split(":")
    if len(parts) != 2 or not all(p.isdigit() and len(p) == 2 for p in parts):
        raise ValueError('time must be in "HH:MM" format')
    hour, minute = (int(p) for p in parts)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("time out of range")
    return f"{hour:02d}:{minute:02d}"


def _valid_activity_time(value: Optional[str]) -> Optional[str]:
    """Validate an optional activity time-of-day.

    Accepts strict "HH:MM" (24h) or empty/None, which both normalize to None
    ("no time"). Unlike schedule times, "" is NOT a disabled sentinel here.
    """
    if not value:
        return None
    parts = value.split(":")
    if len(parts) != 2 or not all(p.isdigit() and len(p) == 2 for p in parts):
        raise ValueError("time must be in HH:MM format")
    hour, minute = (int(p) for p in parts)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("time must be in HH:MM format")
    return f"{hour:02d}:{minute:02d}"


class WeightIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    weight_kg: float = Field(gt=0)
    time: Optional[str] = None

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_time(value)


class ExerciseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    time: Optional[str] = None
    exercise_type: str
    duration_min: int = Field(gt=0)

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_time(value)

    @field_validator("exercise_type")
    @classmethod
    def validate_exercise_type(cls, value: str) -> str:
        if value not in EXERCISE_TYPES:
            raise ValueError("unknown exercise_type")
        return value


NutrientGrams = Annotated[float, Field(ge=0, le=PACKET_MAX_AMOUNT, allow_inf_nan=False)]


class NutrientsIn(BaseModel):
    """The nutrients in a whole meal, in grams. A missing one is not known."""

    model_config = ConfigDict(extra="forbid")

    protein: Optional[NutrientGrams] = None
    carbs: Optional[NutrientGrams] = None
    sugar: Optional[NutrientGrams] = None
    fat: Optional[NutrientGrams] = None
    saturates: Optional[NutrientGrams] = None
    fibre: Optional[NutrientGrams] = None
    salt: Optional[NutrientGrams] = None


class MealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    time: Optional[str] = None
    calories: float = Field(gt=0)
    description: Optional[str] = None

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_time(value)


    @field_validator("description")
    @classmethod
    def validate_description(cls, value: Optional[str]) -> Optional[str]:
        value = (value or "").strip()
        if len(value) > MEAL_DESCRIPTION_MAX:
            raise ValueError(
                f"description must be at most {MEAL_DESCRIPTION_MAX} characters"
            )
        return value or None


class NewMealIn(MealIn):
    """A new meal can bring its nutrients. An edit cannot: the server changes them
    with the calories."""

    nutrients: Optional[NutrientsIn] = None


class SavedMealIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(max_length=SAVED_MEAL_NAME_MAX)
    calories: float = Field(gt=0, le=NL_MAX_KCAL)
    nutrients: Optional[NutrientsIn] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not saved_meals.meal_key(value):
            raise ValueError("the name needs a letter or a number")
        return value


class ParseIn(BaseModel):
    """One sentence for natural-language logging."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=NL_MAX_TEXT)


class PlateIn(BaseModel):
    """A photo of a plate in base64, and what the user knows about the food."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    photo: str
    name: str = Field(default="", max_length=SAVED_MEAL_NAME_MAX)
    weight_g: Optional[float] = Field(
        default=None, ge=1, le=PLATE_MAX_GRAMS, allow_inf_nan=False
    )


class PacketIn(BaseModel):
    """The digits below a barcode."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[0-9]{8,14}$")


class MoodIn(BaseModel):
    """Mood check-in payload: mood 1-5, optional note of at most 500 characters.
    ``date`` is optional and defaults to the host-local today, so a client can
    log "how I feel right now" without knowing the server's calendar."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(default_factory=lambda: date.today().isoformat())
    time: Optional[str] = None
    mood: int = Field(ge=1, le=5)
    note: Optional[str] = None

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_time(value)

    @field_validator("note")
    @classmethod
    def validate_note(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and len(value) > 500:
            raise ValueError("note must be at most 500 characters")
        return value


class HabitIn(BaseModel):
    """Habit check-in payload: ``habit_type`` must be one of the fixed v1
    catalogue in constants.HABIT_TYPES. ``date`` is optional and defaults to
    the host-local today (same posture as MoodIn)."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(default_factory=lambda: date.today().isoformat())
    time: Optional[str] = None
    habit_type: str

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_time(value)

    @field_validator("habit_type")
    @classmethod
    def validate_habit_type(cls, value: str) -> str:
        if value not in HABIT_TYPES:
            raise ValueError("unknown habit_type")
        return value


class RestDayIn(BaseModel):
    """Rest day payload; ``date`` defaults to the host-local today."""

    model_config = ConfigDict(extra="forbid")

    date: str = Field(default_factory=lambda: date.today().isoformat())

    @field_validator("date")
    @classmethod
    def validate_date(cls, value: str) -> str:
        return _valid_date(value)


class QuestLevelIn(BaseModel):
    level: Literal["easy", "normal", "challenge"]


class QuestReplaceIn(BaseModel):
    """The quest that the coach offered. Without a key, the app chooses."""

    key: str


class CoachIn(BaseModel):
    """How the day is, in the words of the user."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=COACH_MAX_TEXT)


class CoachWishIn(BaseModel):
    want: Literal["easier", "shorter"]


class PushSubscribeIn(BaseModel):
    endpoint: str
    p256dh: str
    auth: str

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("endpoint must be a valid http(s) URL")
        return value

    @field_validator("p256dh", "auth")
    @classmethod
    def validate_key(cls, value: str) -> str:
        if not value:
            raise ValueError("key must not be empty")
        return value


class PushUnsubscribeIn(BaseModel):
    endpoint: str

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("endpoint must be a valid http(s) URL")
        return value


def _valid_weight_unit(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ("kg", "st-lb"):
        raise ValueError('unit must be "kg" or "st-lb"')
    return value


def _valid_height_unit(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ("cm", "ft-in"):
        raise ValueError('height_unit must be "cm" or "ft-in"')
    return value


def _valid_weight_display(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ("lb", "st-lb"):
        raise ValueError('weight_display must be "lb" or "st-lb"')
    return value


def _valid_theme(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ("system", "light", "dark"):
        raise ValueError('theme must be "system", "light", or "dark"')
    return value


def _valid_accent(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ACCENT_COLORS:
        raise ValueError(f"accent must be one of {', '.join(ACCENT_COLORS)}")
    return value


def _valid_primary_goal(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in PRIMARY_GOALS:
        raise ValueError(f"primary_goal must be one of {', '.join(PRIMARY_GOALS)}")
    return value


def _valid_activity_level(value: Optional[str]) -> Optional[str]:
    if value is not None and value not in ACTIVITY_LEVELS:
        raise ValueError(
            f"activity_level must be one of {', '.join(ACTIVITY_LEVELS)}"
        )
    return value


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_weight: Optional[float] = Field(default=None, gt=0)
    target_bmi: Optional[float] = Field(default=None, gt=10, le=40)
    tip_time: Optional[str] = None
    reminder_time: Optional[str] = None
    reminder_weekday: Optional[int] = Field(default=None, ge=0, le=6)
    exercise_time: Optional[str] = None
    summary_push: Optional[bool] = None
    start_weight_override: Optional[float] = Field(default=None, gt=0)
    height_cm: Optional[float] = Field(default=None, gt=0)
    weight_unit: Optional[str] = None  # "kg" | "st-lb"
    height_unit: Optional[str] = None  # "cm" | "ft-in"
    target_unit: Optional[str] = None  # "kg" | "st-lb"
    weight_display: Optional[str] = None  # "lb" | "st-lb"
    theme: Optional[str] = None  # "system" | "light" | "dark"
    accent: Optional[str] = None  # "purple" | "teal" | "blue" | "green" | "orange"
    # Goals & lifestyle (user-onboarding): all optional; lists are JSON lists.
    primary_goal: Optional[str] = None
    secondary_goals: list[str] = Field(default_factory=list)
    health_domains: list[str] = Field(default_factory=list)
    activity_level: Optional[str] = None

    @field_validator("tip_time", "reminder_time", "exercise_time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_time(value)

    @field_validator("weight_unit", "target_unit")
    @classmethod
    def validate_weight_unit(cls, value: Optional[str]) -> Optional[str]:
        return _valid_weight_unit(value)

    @field_validator("height_unit")
    @classmethod
    def validate_height_unit(cls, value: Optional[str]) -> Optional[str]:
        return _valid_height_unit(value)

    @field_validator("weight_display")
    @classmethod
    def validate_weight_display(cls, value: Optional[str]) -> Optional[str]:
        return _valid_weight_display(value)

    @field_validator("theme")
    @classmethod
    def validate_theme(cls, value: Optional[str]) -> Optional[str]:
        return _valid_theme(value)

    @field_validator("accent")
    @classmethod
    def validate_accent(cls, value: Optional[str]) -> Optional[str]:
        return _valid_accent(value)

    @field_validator("primary_goal")
    @classmethod
    def validate_primary_goal(cls, value: Optional[str]) -> Optional[str]:
        return _valid_primary_goal(value)

    @field_validator("activity_level")
    @classmethod
    def validate_activity_level(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_level(value)


class OnboardingIn(BaseModel):
    """Body for POST /api/onboarding — the atomic wizard completion payload.

    AD6: target_bmi carries only gt=0 at the field level; the (10, 40] bounds
    live in the model validator, which runs AFTER the height check — so a
    missing or non-positive height surfaces before any BMI-bound error.
    """

    model_config = ConfigDict(extra="forbid")

    height_cm: float = Field(gt=0)  # required, positive
    weight_kg: float = Field(gt=0)  # required, positive (today's first entry)
    target_weight: Optional[float] = Field(default=None, gt=0)
    target_bmi: Optional[float] = Field(default=None, gt=0)  # bounds in validator
    weight_unit: Optional[str] = None  # "kg" | "st-lb"
    height_unit: Optional[str] = None  # "cm" | "ft-in"
    target_unit: Optional[str] = None  # "kg" | "st-lb"
    weight_display: Optional[str] = None  # "lb" | "st-lb"
    tip_time: Optional[str] = None
    reminder_time: Optional[str] = None
    reminder_weekday: Optional[int] = Field(default=None, ge=0, le=6)
    exercise_time: Optional[str] = None
    # Goals & lifestyle (user-onboarding): all optional; lists are JSON lists.
    primary_goal: Optional[str] = None
    secondary_goals: list[str] = Field(default_factory=list)
    health_domains: list[str] = Field(default_factory=list)
    activity_level: Optional[str] = None

    @field_validator("tip_time", "reminder_time", "exercise_time")
    @classmethod
    def validate_time(cls, value: Optional[str]) -> Optional[str]:
        return _valid_time(value)

    @field_validator("weight_unit", "target_unit")
    @classmethod
    def validate_weight_unit(cls, value: Optional[str]) -> Optional[str]:
        return _valid_weight_unit(value)

    @field_validator("height_unit")
    @classmethod
    def validate_height_unit(cls, value: Optional[str]) -> Optional[str]:
        return _valid_height_unit(value)

    @field_validator("weight_display")
    @classmethod
    def validate_weight_display(cls, value: Optional[str]) -> Optional[str]:
        return _valid_weight_display(value)

    @field_validator("primary_goal")
    @classmethod
    def validate_primary_goal(cls, value: Optional[str]) -> Optional[str]:
        return _valid_primary_goal(value)

    @field_validator("activity_level")
    @classmethod
    def validate_activity_level(cls, value: Optional[str]) -> Optional[str]:
        return _valid_activity_level(value)

    @model_validator(mode="after")
    def _check_target(self) -> "OnboardingIn":
        if (self.target_weight is None) == (self.target_bmi is None):
            raise ValueError("exactly one of target_weight or target_bmi is required")
        # AD6: BMI bounds are checked here — AFTER height presence/positivity
        # (height_cm's field-level gt=0 has already run by this point), so a
        # bad height never reports a BMI-bound error.
        if self.target_bmi is not None and not (10 < self.target_bmi <= 40):
            raise ValueError("target_bmi must be in (10, 40]")
        return self


# ---- serialization ------------------------------------------------------


def _weight_view(
    weight_kg: Optional[float], height_cm: Optional[float]
) -> dict[str, Any]:
    """Raw derived display values (lb/stone/stone_lb/bmi) for one weight;
    None-safe so the SPA just formats without null-guarding every field."""
    if weight_kg is None:
        return {"lb": None, "stone": None, "stone_lb": None, "bmi": None}
    display = weight_display(weight_kg, height_cm)
    return {
        "lb": display.lb,
        "stone": display.stone,
        "stone_lb": display.stone_lb,
        "bmi": display.bmi,
    }


def _entry_dict(entry: WeightEntry, height_cm: Optional[float]) -> dict[str, Any]:
    view = _weight_view(entry.weight_kg, height_cm)
    return {
        "id": entry.id,
        "date": entry.date,
        "time": entry.time,
        "weight_kg": entry.weight_kg,
        "lb": view["lb"],
        "stone": view["stone"],
        "stone_lb": view["stone_lb"],
        "bmi": view["bmi"],
        "created_at": entry.created_at,
    }


def _exercise_dict(entry: ExerciseEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "date": entry.date,
        "time": entry.time,
        "exercise_type": entry.exercise_type,
        "duration_min": entry.duration_min,
        "created_at": entry.created_at,
    }


def _nutrients(payload: Optional[NutrientsIn]) -> Optional[Nutrients]:
    return None if payload is None else Nutrients(**payload.model_dump())


def _meal_dict(entry: MealEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "date": entry.date,
        "time": entry.time,
        "calories": entry.calories,
        "description": entry.description,
        "nutrients": asdict(entry.nutrients) if entry.nutrients else None,
        "created_at": entry.created_at,
    }


def _mood_dict(entry: MoodEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "date": entry.date,
        "time": entry.time,
        "mood": entry.mood,
        "note": entry.note,
        "created_at": entry.created_at,
    }


def _habit_dict(entry: HabitEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "date": entry.date,
        "time": entry.time,
        "habit_type": entry.habit_type,
        "created_at": entry.created_at,
    }


def _summary_view(
    entries: list[WeightEntry], settings: Any, height_cm: Optional[float]
) -> dict[str, Any]:
    """Summary dict: canonical *_kg keys plus raw multi-unit siblings.
    BMI rides along on real weights (baseline/current/target) but not on
    deltas (lost/remaining), where it would be meaningless. The target is the
    shared resolved kg (target_weight precedence over target_bmi), so summary
    and rewards can never disagree. The healthy range and target status ride
    along too, null when height (or target, for status) is unset."""
    baseline = compute_baseline(entries, settings.start_weight_override)
    current = compute_current(entries)
    target = resolve_target_kg(
        settings.target_weight, settings.target_bmi, settings.height_cm
    )
    values = (
        ("baseline", baseline),
        ("current", current),
        ("lost", compute_lost(baseline, current)),
        ("target", target),
        ("remaining", remaining_to_target(current, target)),
    )
    summary: dict[str, Any] = {}
    for name, value in values:
        summary[f"{name}_kg"] = value
        view = _weight_view(value, height_cm)
        summary[f"{name}_lb"] = view["lb"]
        summary[f"{name}_stone"] = view["stone"]
        summary[f"{name}_stone_lb"] = view["stone_lb"]
        if name in ("baseline", "current", "target"):
            summary[f"{name}_bmi"] = view["bmi"]
    healthy = healthy_weight_range(height_cm)
    summary["healthy_min_kg"] = healthy[0] if healthy is not None else None
    summary["healthy_max_kg"] = healthy[1] if healthy is not None else None
    status_bmi = calculate_bmi(target, height_cm) if target is not None else None
    summary["target_status"] = (
        classify_bmi(status_bmi) if status_bmi is not None else None
    )
    return summary


# ---- auth helpers ------------------------------------------------------


def _user_view(user: User) -> dict[str, Any]:
    """Public identity fields only — never password_hash or salt."""
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "created_at": user.created_at,
    }


def _session_expiry() -> datetime:
    """UTC instant 30 days from now; DB row and cookie share it."""
    return datetime.now(timezone.utc) + timedelta(seconds=SESSION_EXPIRY_SECONDS)


def _set_session_cookie(
    response: Response, token: str, expires_at: datetime
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_EXPIRY_SECONDS,
        expires=expires_at,
        path=SESSION_COOKIE_PATH,
        httponly=True,
        samesite=SESSION_COOKIE_SAMESITE,
        secure=SESSION_COOKIE_SECURE,
    )


async def _establish_session(
    response: Response, db: Database, user: User
) -> None:
    """Create a session row and stamp its token on the response cookie."""
    token = generate_session_token()
    expires_at = _session_expiry()
    await run_db(
        db.create_session,
        user.id,
        hash_session_token(token),
        expires_at.strftime("%Y-%m-%d %H:%M:%S"),
    )
    _set_session_cookie(response, token, expires_at)


def _refuse_wait(seconds: int) -> None:
    """429 when the limiter asks the client to wait."""
    if seconds > 0:
        minutes = -(-seconds // 60)
        unit = "minute" if minutes == 1 else "minutes"
        raise HTTPException(
            status_code=429,
            detail=f"too many attempts, try again in {minutes} {unit}",
            headers={"Retry-After": str(seconds)},
        )


def _count_attempt(request: Request, account: str = "") -> str:
    """Count one attempt from the client's address, and one on ``account`` if
    given; return the address key. When one of the two must wait, neither
    counts. The address comes from the local Tailscale proxy, which uvicorn
    trusts."""
    addresses = request.app.state.address_throttle
    accounts = request.app.state.account_throttle
    address = address_key(request.client.host if request.client else "unknown")
    now = time.monotonic()
    if account:
        _refuse_wait(max(addresses.wait(address, now), accounts.wait(account, now)))
        accounts.take(account, now)
    _refuse_wait(addresses.take(address, now))
    return address


# ---- authentication routes ----------------------------------------------


@router.post("/api/auth/register", status_code=201)
async def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Create an account for a person who has the invite code. The code is
    checked first, so nobody else learns which usernames exist."""
    address = _count_attempt(request)
    if not INVITE_CODE:
        raise HTTPException(status_code=403, detail="registration is closed")
    if not hmac.compare_digest(
        payload.invite_code.strip().encode(), INVITE_CODE.encode()
    ):
        raise HTTPException(status_code=403, detail="wrong invite code")
    salt = generate_password_salt()
    password_hash = await asyncio.to_thread(hash_password, payload.password, salt)
    try:
        user = await run_db(
            db.create_user, payload.username, password_hash, salt, payload.email
        )
    except DuplicateUsernameError:
        raise HTTPException(status_code=409, detail="username already taken")
    except DuplicateEmailError:
        raise HTTPException(status_code=409, detail="email already in use")
    request.app.state.address_throttle.give_back(address)
    await _establish_session(response, db, user)
    logger.info("registered user %s", user.username)
    return _user_view(user)


@router.post("/api/auth/login")
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    account = account_key("login", payload.username)
    address = _count_attempt(request, account)
    user = await run_db(db.get_user_by_username, payload.username)
    # An unknown username costs the same hash, so the time does not reveal it.
    salt = user.salt if user is not None else generate_password_salt()
    expected = user.password_hash if user is not None else ""
    correct = await asyncio.to_thread(
        verify_password, payload.password, salt, expected
    )
    if user is None or not correct:
        raise HTTPException(status_code=401, detail="invalid username or password")
    request.app.state.account_throttle.clear(account)
    request.app.state.address_throttle.give_back(address)
    await _establish_session(response, db, user)
    logger.info("logged in user %s", user.username)
    return _user_view(user)


@router.get("/api/auth/me")
async def me(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    # AD4 default: one settings read per call. needs_onboarding derives from
    # the onboarding_complete row — absent means the account predates the
    # wizard (or never finished it) and must be surfaced once.
    settings = await run_db(db.get_settings, user.id)
    view = _user_view(user)
    view["needs_onboarding"] = not settings.onboarding_complete
    return view


@router.put("/api/auth/me")
async def update_me(
    payload: EmailIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Set or update the authenticated account's email (required for accounts
    created before registration collected one).

    The address must not already belong to another account: account recovery
    is only safe when an email has exactly one owner."""
    try:
        updated = await run_db(db.set_user_email, user.id, payload.email)
    except DuplicateEmailError:
        raise HTTPException(status_code=409, detail="email already in use")
    logger.info("updated email for user %s", user.username)
    return _user_view(updated)


@router.put("/api/auth/password")
async def change_password(
    payload: ChangePasswordIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    """Set a new password after a check of the current one. This device stays
    logged in; every other session and open reset link ends.

    A wrong password is a 403: the SPA reads a 401 as an ended session. Only the
    account counts the guesses, because the login shares the address limit."""
    account = account_key("password", user.username)
    _refuse_wait(request.app.state.account_throttle.take(account, time.monotonic()))
    correct = await asyncio.to_thread(
        verify_password, payload.current_password, user.salt, user.password_hash
    )
    if not correct:
        raise HTTPException(status_code=403, detail="the current password is wrong")
    salt = generate_password_salt()
    password_hash = await asyncio.to_thread(hash_password, payload.new_password, salt)
    session = hash_session_token(request.cookies.get(SESSION_COOKIE_NAME, ""))
    await run_db(db.change_user_password, user.id, password_hash, salt, session)
    request.app.state.account_throttle.clear(account)
    logger.info("password changed for user %s", user.username)
    return {"ok": True}


@router.post("/api/auth/delete-account")
async def delete_account(
    payload: DeleteAccountIn,
    request: Request,
    response: Response,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    """Delete the account and all its data after a check of the password. It
    shares the guess limit with the password change, for the same reasons."""
    account = account_key("password", user.username)
    _refuse_wait(request.app.state.account_throttle.take(account, time.monotonic()))
    correct = await asyncio.to_thread(
        verify_password, payload.password, user.salt, user.password_hash
    )
    if not correct:
        raise HTTPException(status_code=403, detail="the password is wrong")
    request.app.state.recipe_jobs.drop(user.id)
    await run_db(db.delete_user, user.id)
    request.app.state.account_throttle.clear(account)
    response.delete_cookie(SESSION_COOKIE_NAME, path=SESSION_COOKIE_PATH)
    logger.info("deleted the account of user %d", user.id)
    return {"ok": True}


@router.post("/api/auth/logout")
async def logout(
    request: Request,
    response: Response,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    await run_db(db.delete_session, hash_session_token(token))
    response.delete_cookie(SESSION_COOKIE_NAME, path=SESSION_COOKIE_PATH)
    logger.info("logged out user %s", user.username)
    return {"ok": True}


async def _send_reset_link(db: Database, email: str) -> None:
    """Email a one-time reset link when an account has this address. When SMTP
    is unconfigured or delivery fails, the raw token is logged instead."""
    user = await run_db(db.get_user_by_email, email)
    if user is None:
        return
    token = generate_reset_token()
    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=RESET_TOKEN_EXPIRY_SECONDS
    )
    await run_db(
        db.create_reset_token,
        user.id,
        hash_reset_token(token),
        expires_at.strftime("%Y-%m-%d %H:%M:%S"),
    )
    reset_url = f"{PUBLIC_URL}/?reset={token}"
    sent = await asyncio.to_thread(mailer.send_reset_email, email, reset_url)
    if not sent:
        # The operator recovers the link from this log line.
        logger.warning(
            "password reset email not sent to %s; dev fallback token: %s",
            email,
            token,
        )


@router.post("/api/auth/forgot-password")
async def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    background: BackgroundTasks,
    db: Database = Depends(get_db),
) -> dict[str, str]:
    """Accept a request for a reset link.

    The answer is the same for every address, and it goes out before the
    account lookup, so neither its text nor its time reveals an account."""
    _count_attempt(request, account_key("reset", payload.email))
    background.add_task(_send_reset_link, db, payload.email)
    return {"message": "If that email exists, a reset link is on its way"}


@router.post("/api/auth/reset-password")
async def reset_password(
    payload: ResetPasswordIn,
    request: Request,
    db: Database = Depends(get_db),
) -> dict[str, str]:
    """Set a new password with a one-time reset token.

    Missing, expired, and already-used tokens are all rejected identically
    (422). A successful reset rotates the scrypt hash/salt, consumes the
    token, and revokes every session for the account atomically.
    """
    address = _count_attempt(request)
    token_hash = hash_reset_token(payload.token)
    user = await run_db(db.get_user_by_reset_token, token_hash)
    if user is None:
        raise HTTPException(status_code=422, detail="invalid or expired reset token")
    salt = generate_password_salt()
    password_hash = await asyncio.to_thread(hash_password, payload.password, salt)
    await run_db(
        db.reset_user_password, user.id, password_hash, salt, token_hash
    )
    request.app.state.address_throttle.give_back(address)
    request.app.state.account_throttle.clear(account_key("login", user.username))
    logger.info("password reset for user %s", user.username)
    return {"message": "password reset — you can log in now"}


# ---- onboarding ---------------------------------------------------------


@router.post("/api/onboarding")
async def complete_onboarding(
    payload: OnboardingIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    """Atomic wizard completion: settings + today's first weight + rewards in
    one database transaction. Idempotent — re-POSTing overwrites settings and
    upserts today's entry rather than duplicating it."""
    before = await run_db(db.list_active_rewards, user.id)
    await run_db(
        db.complete_onboarding, user.id, payload.model_dump(exclude_unset=True)
    )
    after = await run_db(db.list_active_rewards, user.id)
    await _celebrate_if_earned(db, request.app.state.vapid, user.id, before, after)
    logger.info("completed onboarding for user %s", user.username)
    return {"ok": True}


# ---- weight -------------------------------------------------------------


@router.get("/api/weight")
async def get_weight(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_entries, user.id)
    settings = await run_db(db.get_settings, user.id)
    summary = _summary_view(entries, settings, settings.height_cm)
    return {
        "entries": [_entry_dict(e, settings.height_cm) for e in entries],
        "summary": summary,
    }


@router.post("/api/weight")
async def upsert_weight(
    payload: WeightIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> JSONResponse:
    before = await run_db(db.list_active_rewards, user.id)
    existing = await run_db(db.get_entry_by_date, user.id, payload.date)
    entry = await run_db(
        db.upsert_entry, user.id, payload.date, payload.weight_kg, payload.time
    )
    after = await run_db(db.list_active_rewards, user.id)
    await _celebrate_if_earned(db, request.app.state.vapid, user.id, before, after)
    settings = await run_db(db.get_settings, user.id)
    status_code = 200 if existing is not None else 201
    return JSONResponse(
        status_code=status_code, content=_entry_dict(entry, settings.height_cm)
    )


@router.put("/api/weight/{entry_id}")
async def edit_weight(
    entry_id: int,
    payload: WeightIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    # Ownership + date-conflict checks live in update_entry: a cross-user id
    # surfaces as 404 (checked first), and moving onto another entry's date
    # surfaces as 409 rather than silently overwriting that day's weight.
    before = await run_db(db.list_active_rewards, user.id)
    try:
        entry = await run_db(
            db.update_entry,
            user.id,
            entry_id,
            payload.date,
            payload.weight_kg,
            payload.time,
        )
    except DuplicateDateError:
        raise HTTPException(status_code=409, detail="date already has an entry")
    if entry is None:
        raise HTTPException(status_code=404, detail="entry not found")
    after = await run_db(db.list_active_rewards, user.id)
    await _celebrate_if_earned(db, request.app.state.vapid, user.id, before, after)
    settings = await run_db(db.get_settings, user.id)
    logger.info("updated weight for user %s", user.username)
    return _entry_dict(entry, settings.height_cm)


@router.delete("/api/weight/{entry_id}")
async def delete_weight(
    entry_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE (WHERE id AND user_id): a cross-user
    # id deletes nothing and surfaces as 404, leaking no information.
    before = await run_db(db.list_active_rewards, user.id)
    deleted = await run_db(db.delete_entry, user.id, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="entry not found")
    after = await run_db(db.list_active_rewards, user.id)
    await _celebrate_if_earned(db, request.app.state.vapid, user.id, before, after)
    return {"deleted": True}


# ---- activity logging: exercise and meal entries ---------------------------


@router.get("/api/exercise")
async def get_exercise(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_exercise, user.id)
    return {"entries": [_exercise_dict(e) for e in entries]}


@router.post("/api/exercise", status_code=201)
async def add_exercise(
    payload: ExerciseIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    entry = await run_db(
        db.insert_exercise,
        user.id,
        payload.date,
        payload.exercise_type,
        payload.duration_min,
        payload.time,
    )
    logger.info(
        "logged %s exercise for user %s", payload.exercise_type, user.username
    )
    return _exercise_dict(entry)


@router.put("/api/exercise/{entry_id}")
async def edit_exercise(
    entry_id: int,
    payload: ExerciseIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    # Ownership is enforced in the UPDATE (WHERE id AND user_id): a cross-user
    # id updates nothing and surfaces as 404, leaking no information.
    entry = await run_db(
        db.update_exercise,
        user.id,
        entry_id,
        payload.date,
        payload.time,
        payload.exercise_type,
        payload.duration_min,
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="entry not found")
    logger.info(
        "updated %s exercise for user %s", payload.exercise_type, user.username
    )
    return _exercise_dict(entry)


@router.delete("/api/exercise/{entry_id}")
async def delete_exercise(
    entry_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE (WHERE id AND user_id): a cross-user
    # id deletes nothing and surfaces as 404, leaking no information.
    deleted = await run_db(db.delete_exercise, user.id, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"deleted": True}


@router.get("/api/meals")
async def get_meals(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_meals, user.id)
    return {"entries": [_meal_dict(e) for e in entries]}


@router.post("/api/meals", status_code=201)
async def add_meal(
    payload: NewMealIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    entry = await run_db(
        db.insert_meal,
        user.id,
        payload.date,
        payload.calories,
        payload.time,
        payload.description,
        _nutrients(payload.nutrients),
    )
    logger.info("logged meal for user %s", user.username)
    return _meal_dict(entry)


@router.put("/api/meals/{entry_id}")
async def edit_meal(
    entry_id: int,
    payload: MealIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    # Ownership is enforced in the UPDATE (WHERE id AND user_id): a cross-user
    # id updates nothing and surfaces as 404, leaking no information.
    entry = await run_db(
        db.update_meal,
        user.id,
        entry_id,
        payload.date,
        payload.time,
        payload.calories,
        payload.description,
        # A client that does not send the field does not erase it.
        "description" not in payload.model_fields_set,
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="entry not found")
    logger.info("updated meal for user %s", user.username)
    return _meal_dict(entry)


@router.delete("/api/meals/{entry_id}")
async def delete_meal(
    entry_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE (WHERE id AND user_id): a cross-user
    # id deletes nothing and surfaces as 404, leaking no information.
    deleted = await run_db(db.delete_meal, user.id, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"deleted": True}


# ---- saved meals --------------------------------------------------------------


@router.get("/api/saved-meals")
async def get_saved_meals(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    meals = await run_db(db.list_saved_meals, user.id)
    return {"meals": [asdict(meal) for meal in meals]}


@router.post("/api/saved-meals", status_code=201)
async def add_saved_meal(
    payload: SavedMealIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Save a meal. A meal with the same name gets the new calories."""
    key = saved_meals.meal_key(payload.name)
    meal = await run_db(
        db.save_meal,
        user.id,
        payload.name,
        key,
        payload.calories,
        _nutrients(payload.nutrients),
    )
    if meal is None:
        raise HTTPException(
            status_code=409, detail=f"you can save at most {SAVED_MEALS_MAX} meals"
        )
    return asdict(meal)


@router.delete("/api/saved-meals/{meal_id}")
async def delete_saved_meal(
    meal_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE, as for logged meals.
    if not await run_db(db.delete_saved_meal, user.id, meal_id):
        raise HTTPException(status_code=404, detail="saved meal not found")
    return {"deleted": True}


# ---- natural-language logging (R5) ------------------------------------------


async def _ask_model(state: State, body: dict[str, Any], limit_s: float) -> str:
    return await ai_client.ask(state.ai_url, state.ai_lock, body, limit_s)


@contextmanager
def _model_faults() -> Iterator[None]:
    """503 when the model does not answer, or when its answer is not usable.
    The reason in the log never holds what the user sent."""
    try:
        yield
    except (ai_client.ModelError, TimeoutError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ai_client.ModelError) else type(exc).__name__
        logger.warning("the language model gave no usable answer: %s", reason)
        raise HTTPException(status_code=503, detail="not available") from exc


@router.get("/api/log/parse")
async def get_parse_state(
    request: Request, _user: User = Depends(require_user)
) -> dict[str, bool]:
    """Whether the server has a model, so the app can hide the feature."""
    state = request.app.state
    return {"enabled": bool(state.ai_url), "dictation": bool(state.dictation_program)}


@router.post("/api/log/parse")
async def parse_log(
    payload: ParseIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Propose entries for one sentence. This stores nothing, and the sentence
    must never reach the log."""
    state = request.app.state
    if not state.ai_url:
        raise HTTPException(status_code=503, detail="not available")
    saved = await run_db(db.list_saved_meals, user.id)
    match = saved_meals.whole_text_match(payload.text, saved, date.today())
    if match:
        return {"entries": [asdict(match)]}
    _refuse_wait(state.parse_limit.take(user.id, time.monotonic()))
    with _model_faults():
        answer = await _ask_model(state, nl_log.build_request(payload.text), NL_TIMEOUT_S)
        entries = nl_log.read_answer(answer, payload.text, date.today())
    entries = saved_meals.use_saved_meals(entries, saved)
    return {"entries": [asdict(entry) for entry in entries]}


@router.post("/api/dictate")
async def dictate(
    request: Request, user: User = Depends(require_user)
) -> dict[str, str]:
    """The words in a short recording: 16-bit samples, one channel, 16 kHz.
    This stores nothing, and the words must never reach the log."""
    state = request.app.state
    if not state.dictation_program:
        raise HTTPException(status_code=503, detail="not available")
    samples = await _read_body(request, DICTATION_MAX_BYTES)
    if not samples or len(samples) % 2:
        raise HTTPException(status_code=422, detail="the recording is not valid")
    _refuse_wait(state.dictation_limit.take(user.id, time.monotonic()))
    try:
        # One at a time: the program uses many processor cores.
        async with asyncio.timeout(DICTATION_TIMEOUT_S), state.dictation_lock:
            text = await dictation.transcribe(state.dictation_program, samples)
    except (dictation.DictationError, TimeoutError) as exc:
        logger.warning("dictation failed: %s", str(exc) or type(exc).__name__)
        raise HTTPException(status_code=503, detail="not available") from exc
    return {"text": text}


async def _ask_about_photo(
    state: State, user: User, photo: bytes, body: dict[str, Any]
) -> str:
    """The model's answer about ``photo`` of a plate."""
    if not recipe.is_small_jpeg(photo):
        raise HTTPException(status_code=422, detail="the photo must be a small JPEG")
    _refuse_wait(state.photo_limit.take(user.id, time.monotonic()))
    return await _ask_model(state, body, PHOTO_TIMEOUT_S)


def _recipe_job_view(job: Optional[RecipeJob]) -> dict[str, Any]:
    if job is None:
        return {"job": None}
    return {"job": {
        "id": job.id, "state": job.state, "date": job.date, "time": job.time,
        "recipe": asdict(job.recipe) if job.recipe else None,
    }}


async def _push_recipe(state: State, user_id: int, job: RecipeJob) -> None:
    """Tell a user whose app is closed. The dish stays out of the message."""
    subscriptions = await run_db(state.db.list_subscriptions, user_id)
    if subscriptions:
        title, body = RECIPE_MESSAGES[job.state]
        await notifications.send_to_user(
            state.db, user_id, subscriptions, title, body, state.vapid, notif_type="recipe"
        )


@router.post("/api/recipe/read", status_code=202)
async def start_recipe(
    request: Request,
    meal_date: str = Query(alias="date"),
    meal_time: Optional[str] = Query(None, alias="time"),
    user: User = Depends(require_user),
) -> dict[str, Any]:
    """Begin to read the recipe in one JPEG photo, sent as the request body. The
    photo goes only to a temporary folder and to the model at
    WEIGHT_LOSS_AI_URL. ``date`` and ``time`` are for the meal."""
    state = request.app.state
    if not state.ai_url:
        raise HTTPException(status_code=503, detail="not available")
    try:
        job = RecipeJob(
            secrets.token_urlsafe(12), _valid_date(meal_date), _valid_activity_time(meal_time)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    jobs = state.recipe_jobs
    # Before the body, so that one user cannot fill the memory with photos.
    if jobs.is_reading(user.id):
        raise HTTPException(status_code=409, detail="a photo is in progress")
    _refuse_wait(state.photo_limit.take(user.id, time.monotonic()))
    photo = await _read_body(request, RECIPE_PHOTO_MAX_BYTES)
    if not recipe.is_small_jpeg(photo, RECIPE_PHOTO_MAX_SIDE):
        raise HTTPException(status_code=422, detail="the photo must be a small JPEG")
    if jobs.is_reading(user.id):  # another photo came first
        raise HTTPException(status_code=409, detail="a photo is in progress")

    async def ask(body: dict[str, Any]) -> str:
        return await _ask_model(state, body, PHOTO_TIMEOUT_S)

    jobs.start(
        user.id, job,
        lambda: recipe_reader.read_or_once(state.recipe_ocr_python, photo, ask),
        lambda done: _push_recipe(state, user.id, done),
    )
    return _recipe_job_view(job)


@router.get("/api/recipe/read")
async def get_recipe(
    request: Request, user: User = Depends(require_user)
) -> dict[str, Any]:
    """The recipe photo of this user that is in progress or that has a result."""
    return _recipe_job_view(request.app.state.recipe_jobs.get(user.id))


@router.post("/api/recipe/read/{job_id}/seen")
async def see_recipe(
    job_id: str, request: Request, user: User = Depends(require_user)
) -> dict[str, bool]:
    """The app showed the result, so the user needs no notification."""
    job = request.app.state.recipe_jobs.get(user.id)
    if job is None or job.id != job_id or job.state == "reading":
        return {"seen": False}
    job.seen = True
    return {"seen": True}


@router.delete("/api/recipe/read/{job_id}")
async def drop_recipe(
    job_id: str, request: Request, user: User = Depends(require_user)
) -> dict[str, bool]:
    """Stop the reading, or forget the result."""
    return {"deleted": request.app.state.recipe_jobs.drop(user.id, job_id)}


@router.post("/api/plate/read")
async def read_plate(
    request: Request, user: User = Depends(require_user)
) -> dict[str, Any]:
    """Name the foods in one photo of a plate. This stores nothing. The name of
    the meal is in the body and not in the address, so it never reaches the log."""
    state = request.app.state
    if not state.ai_url:
        raise HTTPException(status_code=503, detail="not available")
    # Base64 makes the photo a third larger; the rest is for the other fields.
    body = await _read_body(request, PHOTO_MAX_BYTES * 4 // 3 + 2000)
    try:
        payload = PlateIn.model_validate_json(body)
        photo = base64.b64decode(payload.photo, validate=True)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="the request is not valid") from exc
    with _model_faults():
        answer = await _ask_about_photo(
            state, user, photo, plate.build_request(photo, payload.name, payload.weight_g)
        )
        reading = plate.read_answer(answer, payload.weight_g)
    return {"plate": asdict(reading) if reading else None}


# ---- packets with a barcode -----------------------------------------------------


@router.get("/api/packet")
async def get_packet_state(
    request: Request, _user: User = Depends(require_user)
) -> dict[str, bool]:
    """Whether the server has the list of foods, so the app can hide the scan."""
    return {"enabled": await run_db(packet_list.is_ready, request.app.state.packet_list)}


@router.post("/api/packet")
async def find_packet(
    payload: PacketIn, request: Request, _user: User = Depends(require_user)
) -> dict[str, Any]:
    """The food with this barcode, or null. This stores nothing. The barcode is in
    the body and not in the address, so it never reaches the log."""
    path = request.app.state.packet_list
    if not await run_db(packet_list.is_ready, path):
        raise HTTPException(status_code=503, detail="not available")
    key = packets.code_key(payload.code)
    food = await run_db(packet_list.find, path, key) if key else None
    return {"food": asdict(food) if food else None}


# ---- mood and habit logging (r1-quests-xp S3a) -------------------------------


@router.get("/api/mood")
async def get_mood(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_mood_entries, user.id)
    return {"entries": [_mood_dict(e) for e in entries]}


@router.post("/api/mood", status_code=201)
async def add_mood(
    payload: MoodIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    entry = await run_db(
        db.insert_mood_entry,
        user.id,
        payload.date,
        payload.mood,
        payload.note,
        payload.time,
    )
    logger.info("logged mood for user %s", user.username)
    return _mood_dict(entry)


@router.delete("/api/mood/{entry_id}")
async def delete_mood(
    entry_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE (WHERE id AND user_id): a cross-user
    # id deletes nothing and surfaces as 404, leaking no information.
    deleted = await run_db(db.delete_mood_entry, user.id, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"deleted": True}


@router.get("/api/habits")
async def get_habits(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_habit_entries, user.id)
    return {"entries": [_habit_dict(e) for e in entries]}


@router.post("/api/habits", status_code=201)
async def add_habit(
    payload: HabitIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    entry = await run_db(
        db.insert_habit_entry,
        user.id,
        payload.date,
        payload.habit_type,
        payload.time,
    )
    logger.info("logged %s habit for user %s", payload.habit_type, user.username)
    return _habit_dict(entry)


@router.delete("/api/habits/{entry_id}")
async def delete_habit(
    entry_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    # Ownership is enforced in the DELETE (WHERE id AND user_id): a cross-user
    # id deletes nothing and surfaces as 404, leaking no information.
    deleted = await run_db(db.delete_habit_entry, user.id, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="entry not found")
    return {"deleted": True}


# ---- daily quests (r1-quests-xp) ----------------------------------------


def _quest_dict(quest: Quest) -> dict[str, Any]:
    """Quest row serialization (entry-style: owner id omitted). The response
    field is ``key`` per the daily-quests API contract; the row column is
    ``quest_key``."""
    return {
        "id": quest.id,
        "date": quest.date,
        "key": quest.quest_key,
        "domain": quest.domain,
        "title": quest.title,
        "description": quest.description,
        "xp_value": quest.xp_value,
        "status": quest.status,
        "difficulty": quest.difficulty,
        "source": quest.source,
        "completed_at": quest.completed_at,
        "created_at": quest.created_at,
    }


def _recent_completion_dict(quest: Quest) -> dict[str, Any]:
    """One recent-completion entry on GET /api/xp: identity + catalogue fields
    plus the XP awarded and when it was completed (owner id omitted,
    entry-style)."""
    return {
        "id": quest.id,
        "quest_key": quest.quest_key,
        "title": quest.title,
        "xp_value": quest.xp_value,
        "completed_at": quest.completed_at,
    }


async def _recommendation_history(
    db: Database, user: User, day: date
) -> list[Quest]:
    """The quest rows of the previous RECOMMEND_HISTORY_DAYS days, which
    recommend.py scores. Today's rows stay out, so the result does not move
    during the day. A quest left open on a day off is not a miss."""
    rows = await run_db(
        db.list_quests_between,
        user.id,
        (day - timedelta(days=RECOMMEND_HISTORY_DAYS)).isoformat(),
        day.isoformat(),
    )
    days_off = await run_db(db.list_days_off, user.id)
    return [q for q in rows if q.status != "open" or q.date not in days_off]


async def _quest_plan(
    db: Database, user: User, today: date, settings: AppSettings
) -> QuestPlan:
    """What decides today's quests. The history and yesterday's entries do not
    move during the day, but last night's sleep can arrive after the quests."""
    past = await _recommendation_history(db, user, today)
    days_off = await run_db(db.list_days_off, user.id)
    last_active = [
        await run_db(db.last_active_date, user.id, today - timedelta(days=back))
        for back in range(RETURN_DAYS)
    ]
    nights = await run_db(db.list_health_days, user.id, "sleep", today.isoformat())
    asleep = [night.value for night in nights if night.date == today.isoformat()]
    yesterday = (today - timedelta(days=1)).isoformat()
    limit = day_limit.day_limit(
        asleep[0] if asleep else None,
        (await run_db(db.quest_detection_facts, user.id, yesterday)).exercise_min,
        rest.is_returning(last_active, today, days_off),
        past,
    )
    levels = recommend.quest_levels(past)
    quiet = await run_db(db.is_quiet_day, user.id, today)
    return QuestPlan(
        limit=limit,
        quiet=quiet,
        recovering=rest.needs_recovery(last_active[0], today, days_off),
        tracks_steps=await run_db(db.tracks_steps, user.id, today),
        weights=recommend.rotation_weights(today, settings, past),
        levels=levels,
        avoid=quests.keys_to_avoid(limit.effort, levels, quiet),
    )


async def _ensure_today_quests(
    db: Database, user: User
) -> tuple[list[Quest], QuestPlan, AppSettings]:
    """Generate today's quests when absent, then reconcile open quests against
    the log tables and persist any read-detected completions (source
    'detected'). When a detection actually persists, the 40-XP weekly award
    for any objective it completes is paid in this same request (R6) — plain
    reads stay read-only. Returns (today's rows, today's plan, the user's
    settings) with the persisted state visible to the caller."""
    today = date.today()
    today_str = today.isoformat()
    settings = await run_db(db.get_settings, user.id)
    rows = await run_db(db.list_quests_for_date, user.id, today_str)
    plan = await _quest_plan(db, user, today, settings)
    if not rows:
        rows = await run_db(
            db.insert_quests,
            user.id,
            today_str,
            quests.generate_quests(
                user.id,
                today,
                settings,
                plan.weights,
                plan.levels,
                plan.recovering,
                plan.tracks_steps,
                plan.avoid,
            ),
        )
    rows = await _reconcile_quests(db, user, today_str, rows)
    return rows, plan, settings


async def _reconcile_quests(
    db: Database, user: User, day: str, rows: list[Quest]
) -> list[Quest]:
    """Complete the open quests of ``day`` that its log rows prove, pay any
    weekly award they earn, and return the stored rows."""
    facts = await run_db(db.quest_detection_facts, user.id, day)
    reconciled = quests.reconcile(rows, facts)
    stored_by_id = {q.id: q for q in rows}
    detection_persisted = False
    for candidate in reconciled:
        if (
            candidate.status == "done"
            and candidate.source == "detected"
            and stored_by_id[candidate.id].status != "done"
            and await run_db(db.complete_detected_quest, user.id, candidate.id)
        ):
            detection_persisted = True
    if detection_persisted:
        # R6: a read-detected completion pays the 40-XP weekly award at the
        # moment the objective becomes met — before the caller's next XP read.
        await run_db(db.reconcile_weekly_awards, user.id)
    return await run_db(db.list_quests_for_date, user.id, day)


@router.get("/api/quests")
async def get_quests(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Today's quests: generate-if-missing, reconcile (read-detected
    completions persist), and return the current rows, weigh-in flag,
    replacement availability, the newest 10 history rows, the levels each
    levelled quest offers, and what is special about the day: a quiet day, the
    reason for a light day, and whether an open quest is too hard for it."""
    rows, plan, settings = await _ensure_today_quests(db, user)
    today_str = date.today().isoformat()
    current = [q for q in rows if q.status != "replaced"]
    assigned = await run_db(db.list_assigned_keys_today, user.id, today_str)
    replaced_count = await run_db(db.count_replaced_today, user.id, today_str)
    can_replace, _ = quests.can_replace(
        user.id,
        date.today(),
        assigned,
        replaced_count,
        tracks_steps=plan.tracks_steps,
        avoid=plan.avoid,
    )
    history = await run_db(db.list_quest_history, user.id, today_str, 10)
    return {
        "quests": [_quest_dict(q) for q in current],
        "is_today_weigh_in": quests.is_weigh_in_day(date.today(), settings),
        "can_replace": can_replace,
        "history": [_quest_dict(q) for q in history],
        "levels": {
            key: [
                {"level": level, "minutes": minutes, "xp_value": xp_value}
                for level, minutes, xp_value in options
            ]
            for key, options in QUEST_LEVELS.items()
        },
        "day": {
            "quiet": plan.quiet,
            "reason": None if plan.quiet else plan.limit.reason,
            "too_hard": not plan.quiet
            and bool(quests.too_hard(rows, plan.limit.effort)),
        },
    }


@router.post("/api/quests/ease")
async def ease_quests(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Swap the open quests that are too hard for a light day, for example when
    the sleep data arrived after the quests. It does not use the one replacement
    of the day. Without such a quest it changes nothing."""
    rows, plan, _ = await _ensure_today_quests(db, user)
    leaving = [] if plan.quiet else quests.too_hard(rows, plan.limit.effort)
    swaps = quests.plan_swaps(user.id, date.today(), rows, leaving, plan, "rules")
    await run_db(db.swap_quests, user.id, swaps, EASED_SOURCE)
    logger.info("eased %d quests for user %s", len(swaps), user.username)
    return await get_quests(user, db)


@router.post("/api/quiet-day")
async def start_quiet_day(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Make today a quiet day: quiet quests replace the open ones that do not
    fit, and the day is never a missed day. Only the day is stored, not why.
    Starting it twice is a 200 no-op."""
    rows, plan, _ = await _ensure_today_quests(db, user)
    today = date.today()
    plan.avoid = quests.keys_to_avoid(plan.limit.effort, plan.levels, quiet=True)
    swaps = quests.plan_swaps(
        user.id, today, rows, quests.not_quiet(rows), plan, QUIET_SOURCE
    )
    await run_db(db.start_quiet_day, user.id, today, swaps)
    logger.info("quiet day %s for user %s", today, user.username)
    return await get_quests(user, db)


@router.delete("/api/quiet-day")
async def end_quiet_day(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Back to a usual day: the quests that left come back in place of the quiet
    ones that are still open. 404 when today is not quiet."""
    today = date.today()
    if not await run_db(db.end_quiet_day, user.id, today):
        raise HTTPException(status_code=404, detail="today is not a quiet day")
    logger.info("ended quiet day %s for user %s", today, user.username)
    return await get_quests(user, db)


async def _owned_today_quest(db: Database, user: User, quest_id: int) -> Quest:
    """Resolve a mutation target: foreign/missing ids are 404 and quests from
    another day are 409, per the lifecycle contract."""
    quest_row = await run_db(db.get_quest, user.id, quest_id)
    if quest_row is None:
        raise HTTPException(status_code=404, detail="quest not found")
    if quest_row.date != date.today().isoformat():
        raise HTTPException(status_code=409, detail="quest is not for today")
    return quest_row


@router.post("/api/quests/{quest_id}/complete")
async def complete_quest(
    quest_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Mark a quest done. Idempotent: completing a done quest is a 200 no-op;
    skipped/replaced quests are 409; foreign/missing 404; non-today 409.
    Pays the 40-XP weekly award the moment a met objective first becomes done
    (R6): weekly reconciliation runs after the status write and before level
    computation, so level_up reflects the award. Reports a level-up by diffing
    the level from XP immediately before and after the idempotent transition
    (level_up:{from,to}|null, quiet on repeat)."""
    quest_row = await _owned_today_quest(db, user, quest_id)
    if not quests.completion_allowed(quest_row):
        raise HTTPException(status_code=409, detail="quest cannot be completed")
    level_before = xp.level_from_xp(
        await run_db(db.total_xp_for_user, user.id)
    )
    if quest_row.status == "done":
        # Idempotent repeat: XP is unchanged, so no level-up is reported.
        return {**_quest_dict(quest_row), "level_up": None}
    updated = await run_db(
        db.update_quest_status, user.id, quest_id, "done", source="manual"
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="quest not found")
    # R6: pay the 40-XP weekly award at the moment the quest completes a met
    # objective — before level computation, so level_up reflects the award.
    await run_db(db.reconcile_weekly_awards, user.id)
    level_after = xp.level_from_xp(
        await run_db(db.total_xp_for_user, user.id)
    )
    level_up = (
        {"from": level_before, "to": level_after}
        if level_after > level_before
        else None
    )
    logger.info("completed quest %s for user %s", quest_id, user.username)
    return {**_quest_dict(updated), "level_up": level_up}


@router.post("/api/quests/{quest_id}/skip")
async def skip_quest(
    quest_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Terminal skip with zero XP. Idempotent only for skipped quests; done and
    replaced quests are 409; foreign/missing 404; non-today 409."""
    quest_row = await _owned_today_quest(db, user, quest_id)
    if not quests.skip_allowed(quest_row):
        raise HTTPException(status_code=409, detail="quest cannot be skipped")
    if quest_row.status == "skipped":
        return _quest_dict(quest_row)  # idempotent 200 no-op
    updated = await run_db(db.update_quest_status, user.id, quest_id, "skipped")
    if updated is None:
        raise HTTPException(status_code=404, detail="quest not found")
    logger.info("skipped quest %s for user %s", quest_id, user.username)
    return _quest_dict(updated)


@router.post("/api/quests/{quest_id}/replace")
async def replace_quest(
    quest_id: int,
    payload: Optional[QuestReplaceIn] = None,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Replace an open quest with one eligible fresh key, or with the key that
    the coach offered, if it is still allowed. Requires an open,
    today quest and an available key (one replacement per day, excluding every
    key already assigned or used as a replacement); otherwise 409."""
    quest_row = await _owned_today_quest(db, user, quest_id)
    if quest_row.status != "open":
        raise HTTPException(status_code=409, detail="quest cannot be replaced")
    today = date.today()
    today_str = today.isoformat()
    assigned = await run_db(db.list_assigned_keys_today, user.id, today_str)
    replaced_count = await run_db(db.count_replaced_today, user.id, today_str)
    settings = await run_db(db.get_settings, user.id)
    plan = await _quest_plan(db, user, today, settings)
    allowed, new_key = quests.can_replace(
        user.id,
        today,
        assigned,
        replaced_count,
        plan.weights,
        plan.tracks_steps,
        plan.avoid,
    )
    if payload is not None:
        rows = await run_db(db.list_quests_for_date, user.id, today_str)
        choices = quests.swap_choices(user.id, today, rows, plan, replaced_count)
        new_key = payload.key
        allowed = allowed and new_key in choices.get(quest_id, [])
    if not allowed or new_key is None:
        raise HTTPException(
            status_code=409, detail="replacement limit reached for today"
        )
    draft = quests.draft_for_key(
        new_key, today, plan.levels.get(new_key, DEFAULT_QUEST_LEVEL)
    )
    source = COACH_SOURCE if payload is not None else "manual"
    fresh = await run_db(db.replace_quest, user.id, quest_id, draft, source)
    if fresh is None:  # a different request changed the day at the same moment
        raise HTTPException(status_code=409, detail="quest cannot be replaced")
    logger.info(
        "replaced quest %s with %s for user %s", quest_id, new_key, user.username
    )
    return _quest_dict(fresh)


@router.post("/api/quests/{quest_id}/level")
async def set_quest_level(
    quest_id: int,
    payload: QuestLevelIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Change the level of an open quest from today. A quest without levels,
    or one that is no longer open, is 409; foreign/missing 404. The next
    quest read completes it if the logged minutes already reach the level."""
    quest_row = await _owned_today_quest(db, user, quest_id)
    if quest_row.quest_key not in QUEST_LEVELS:
        raise HTTPException(status_code=409, detail="quest has no levels")
    draft = quests.draft_for_key(quest_row.quest_key, date.today(), payload.level)
    updated = await run_db(db.set_quest_level, user.id, quest_id, draft)
    if updated is None:
        raise HTTPException(status_code=409, detail="quest level cannot be changed")
    logger.info(
        "set quest %s to level %s for user %s", quest_id, payload.level, user.username
    )
    return _quest_dict(updated)


# ---- the coach (R6) ----------------------------------------------------------


async def _coach_choices(
    db: Database, user: User
) -> tuple[list[Quest], QuestPlan, dict[int, list[str]]]:
    """Today's quests, the plan, and what the coach may offer for each quest."""
    rows, plan, _ = await _ensure_today_quests(db, user)
    today = date.today()
    replaced = await run_db(db.count_replaced_today, user.id, today.isoformat())
    return rows, plan, quests.swap_choices(user.id, today, rows, plan, replaced)


def _coach_dict(answer: CoachAnswer, quiet: bool, checked: bool = True) -> dict[str, Any]:
    """``quiet_started`` means that the app made today quiet without a tap.
    ``help`` shows the telephone numbers: for a worrying message, or when the
    model could not check the message (``checked``)."""
    serious = answer.kind in ("eating", "urgent")
    offer = answer.offer
    if quiet and offer is not None and offer.kind == "quiet":
        offer = None
    return {
        "kind": answer.kind,
        "reply": answer.reply,
        "offer": asdict(offer) if offer else None,
        "quiet_started": serious and not quiet,
        "help": serious or not checked,
    }


@router.post("/api/coach")
async def ask_coach(
    payload: CoachIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """One reply to one message, with at most one offer. A worrying message gets
    a fixed text, and an urgent or eating one makes today quiet. The message, the
    reply and the kind must never reach the log or the database. 503 or 429 when
    only the model could answer: the app then shows the help numbers."""
    state = request.app.state
    kind = coach.word_kind(payload.text)
    if kind in ("none", "body"):
        rows, plan, choices = await _coach_choices(db, user)
        note = None if plan.quiet else plan.limit.reason
        try:
            # The message is private: it goes only to a model on this computer.
            if not ai_client.is_local(state.ai_url):
                raise HTTPException(status_code=503, detail="not available")
            _refuse_wait(state.coach_limit.take(user.id, time.monotonic()))
            with _model_faults():
                body = coach.build_request(payload.text, rows, choices, note)
                content = await _ask_model(state, body, COACH_TIMEOUT_S)
                answer = coach.read_answer(content, rows, choices)
        except HTTPException:
            if kind == "none":
                raise
            return _coach_dict(_fixed_answer(kind), plan.quiet, checked=False)
        kind = coach.worst(kind, answer.kind)
        if kind == "none":
            return _coach_dict(answer, plan.quiet)
        if kind == "body":
            return _coach_dict(_fixed_answer(kind), plan.quiet)
    quiet = await run_db(db.is_quiet_day, user.id, date.today())
    if not quiet:
        await start_quiet_day(user, db)
    return _coach_dict(_fixed_answer(kind), quiet)


def _fixed_answer(kind: str) -> CoachAnswer:
    offer = CoachOffer("quiet") if kind == "body" else None
    return CoachAnswer(kind, coach.FIXED_REPLIES[kind], offer)


@router.post("/api/coach/wish")
async def ask_coach_wish(
    payload: CoachWishIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """An easier or shorter quest without the model, as an offer."""
    rows, plan, choices = await _coach_choices(db, user)
    offer = coach.pick_offer(payload.want, rows, choices)
    if offer is not None:
        answer = CoachAnswer("none", coach.SWAP_REPLY, offer)
    elif plan.quiet:
        answer = CoachAnswer("none", coach.QUIET_ALREADY_REPLY)
    else:
        answer = CoachAnswer("none", coach.SMALL_REPLY, CoachOffer("quiet"))
    return _coach_dict(answer, plan.quiet)


@router.get("/api/xp")
async def get_xp(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Derived XP state: the SUM of the user's done quests plus persisted
    weekly awards (total_xp_for_user), mapped through the level curve, plus
    the newest 10 completed quests. No ledger — every value derives from the
    quests and weekly_awards tables on read."""
    total = await run_db(db.total_xp_for_user, user.id)
    level = xp.level_from_xp(total)
    xp_into_next, next_level_at = xp.level_progress(total)
    state = XpState(
        level=level,
        title=xp.title_for_level(level),
        total_xp=total,
        xp_into_next=xp_into_next,
        next_level_at=next_level_at,
    )
    recent = await run_db(db.list_recent_done_quests, user.id, 10)
    return {
        **asdict(state),
        "recent_completions": [_recent_completion_dict(q) for q in recent],
    }


# ---- weekly objectives (r2-completion · S2) --------------------------------


@router.get("/api/weekly")
async def get_weekly(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Per-user weekly objectives: stamps activation on the first read, pays
    the 40-XP award exactly once per met (user, week, goal), and returns the
    current week's progress, a 12-week bounded history, and this read's
    met_flips (goals newly paid, one signal per award)."""
    state = await run_db(db.weekly_state, user.id)
    return {
        "activation": state.activation,
        "current": {
            "week_start": state.current_week,
            "exempt": state.exempt,
            "goals": [asdict(goal) for goal in state.goals],
        },
        "history": state.history,
        "met_flips": state.met_flips,
    }


@router.get("/api/weekly-summary")
async def get_weekly_summary(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The card of the last week, or None without entries. The numbers are the
    ones of now; the sentences are stored (scheduler.py writes them)."""
    now = datetime.now()
    week = weekly_summary.summary_week(now)
    facts = await run_db(db.weekly_summary_facts, user.id, week, now.date())
    template = await run_db(db.get_weekly_summary, user.id, week)
    text = weekly_summary.summary_text(facts, template)
    return {"summary": {"week_start": facts.week, "text": text} if text else None}


@router.get("/api/collectibles")
async def get_collectibles(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Derived cosmetic token shelf in catalogue order (R10: no XP/economy
    impact; R13: derived on read)."""
    facts = await run_db(db.collectible_facts, user.id)
    states = collectibles.states(facts, COLLECTIBLE_CATALOG)
    return {"collectibles": [asdict(state) for state in states]}


# ---- momentum (r1-quests-xp · S2b) ----------------------------------------


@router.get("/api/momentum")
async def get_momentum(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Derived 21-day engagement state for this user: today's tier plus the
    trailing window's successful-day count (Good/Great). Never persisted —
    every value derives from the quest and log tables on read."""
    today = date.today()
    rest_days = await run_db(db.list_days_off, user.id)
    start = momentum.window_start(today, rest_days).isoformat()
    facts = await run_db(db.momentum_facts, user.id, start, today.isoformat())
    return asdict(momentum.momentum_state(facts, today, rest_days))


@router.get("/api/garden")
async def get_garden(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The plants of this user's last Great Days, for the island."""
    facts = await run_db(db.achievement_facts, user.id)
    plants = momentum.daily_plants(facts, DAILY_PLANT_SPOTS)
    return {"plants": [asdict(plant) for plant in plants]}


@router.get("/api/valley")
async def get_valley(
    request: Request, user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The five places that this user's finished quests build, the place of the
    last one, the animal that visits today, and the album of all animals."""
    done = await run_db(db.done_quests_by_domain, user.id)
    places = valley.places({domain: area.count for domain, area in done.items()})
    last = {domain: area.last for domain, area in done.items()}
    today = date.today()
    released = valley.animals(request.app.state.content_batch)
    seen = await run_db(db.valley_visits, user.id)
    visitor = valley.visitor(user.id, today, places, seen, released) if valley.finished_on(last, today) else None
    if visitor is not None and visitor.key not in seen:
        await run_db(db.add_valley_visit, user.id, visitor.key, today)
        seen = await run_db(db.valley_visits, user.id)
        visitor = valley.visitor(user.id, today, places, seen, released)
    return {
        "places": [asdict(place) for place in places],
        "last": valley.last_place(last),
        "visitor": visitor.key if visitor else None,
        "album": [{**asdict(animal), "seen_on": seen.get(animal.key)} for animal in released],
    }


# ---- the shop ------------------------------------------------------------


class ShopUseIn(BaseModel):
    in_use: bool


async def _shop_view(db: Database, user: User, batch: int) -> dict[str, Any]:
    done = await run_db(db.done_quests_by_domain, user.id)
    purchases = await run_db(db.shop_purchases, user.id)
    return {
        "open": True,
        "acorns": shop.balance({domain: area.count for domain, area in done.items()}, purchases),
        "items": [asdict(row) for row in shop.rows(purchases, batch)],
    }


def _open_shop_item(item: str, request: Request) -> ShopItem:
    """The thing with this key, or 404 if it is not in the shop or the shop is
    not open yet."""
    state = request.app.state
    found = shop.find(item, state.content_batch) if state.shop_open else None
    if found is None:
        raise HTTPException(status_code=404, detail="this is not in the shop")
    return found


@router.get("/api/shop")
async def get_shop(
    request: Request, user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The acorns of this user and everything in the shop."""
    if not request.app.state.shop_open:
        return {"open": False, "acorns": 0, "items": []}
    return await _shop_view(db, user, request.app.state.content_batch)


@router.post("/api/shop/{item}")
async def buy_shop_item(
    request: Request,
    user: User = Depends(require_user),
    found: ShopItem = Depends(_open_shop_item),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Buy a thing and put it in use."""
    if not await run_db(db.buy_item, user.id, found):
        raise HTTPException(status_code=409, detail="you do not have enough acorns yet")
    logger.info("user %s bought %s", user.username, found.key)
    return await _shop_view(db, user, request.app.state.content_batch)


@router.put("/api/shop/{item}")
async def use_shop_item(
    request: Request,
    payload: ShopUseIn,
    user: User = Depends(require_user),
    found: ShopItem = Depends(_open_shop_item),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Put a thing on, or take it off."""
    if not await run_db(db.use_item, user.id, found, payload.in_use):
        raise HTTPException(status_code=404, detail="you do not have this yet")
    return await _shop_view(db, user, request.app.state.content_batch)


# ---- streaks -------------------------------------------------------------


@router.get("/api/streaks")
async def get_streaks(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Derive all three streaks from this user's histories — never persisted.

    The engine walks backward from the host-local today: the current partial
    period stays pending, a fully-elapsed empty period breaks the streak.
    """
    exercise = await run_db(db.list_exercise, user.id)
    meals = await run_db(db.list_meals, user.id)
    weights = await run_db(db.list_entries, user.id)
    rest_days = await run_db(db.list_days_off, user.id)
    state = streak_state(exercise, meals, weights, date.today(), rest_days)
    return asdict(state)


# ---- planned rest days (R3) ----------------------------------------------


async def _rest_view(db: Database, user: User) -> dict[str, Any]:
    """Today's rest state and the planned days from today on, oldest first."""
    today = date.today().isoformat()
    days = await run_db(db.list_rest_days, user.id)
    return {"today": today in days, "days": sorted(d for d in days if d >= today)}


@router.get("/api/rest-days")
async def get_rest_days(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    return await _rest_view(db, user)


@router.post("/api/rest-days")
async def add_rest_day(
    payload: RestDayIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Mark today or a future day as a rest day. A day outside the range is
    422; a day that would pass the limit is 409. Marking a day twice is a 200
    no-op."""
    day = date.fromisoformat(payload.date)
    if not rest.can_plan(day, date.today()):
        raise HTTPException(
            status_code=422,
            detail=f"choose today or a day in the next {REST_MAX_DAYS_AHEAD} days",
        )
    if not await run_db(db.add_rest_day, user.id, day):
        raise HTTPException(
            status_code=409,
            detail=f"only {REST_DAYS_PER_SPAN} rest days in any {REST_SPAN_DAYS} days",
        )
    logger.info("marked rest day %s for user %s", day, user.username)
    return await _rest_view(db, user)


@router.delete("/api/rest-days/{day}")
async def delete_rest_day(
    day: date,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Remove a rest day from today on. A past day is history: 409."""
    if day < date.today():
        raise HTTPException(status_code=409, detail="past rest days cannot change")
    if not await run_db(db.delete_rest_day, user.id, day):
        raise HTTPException(status_code=404, detail="rest day not found")
    logger.info("removed rest day %s for user %s", day, user.username)
    return await _rest_view(db, user)


# ---- friends (R10) -------------------------------------------------------


async def _friends_view(db: Database, user: User) -> dict[str, Any]:
    """The friend list. friends.view decides what each friend shows."""
    today = date.today()
    links = await run_db(db.list_friends, user.id, today)
    if not links:
        return {"friends": [], "cheers": friends.CHEERS}
    own_facts = await run_db(db.achievement_facts, user.id)
    rows: list[dict[str, Any]] = []
    for link in links:
        facts = await run_db(db.achievement_facts, link.friend_id)
        total = await run_db(db.total_xp_for_user, link.friend_id)
        rows.append(asdict(friends.view(link, own_facts, facts, total, today)))
    return {"friends": rows, "cheers": friends.CHEERS}


def _count_code_attempt(request: Request, user: User) -> str:
    """Count one friend code that the user entered; 429 after too many."""
    account = account_key("friend", user.username)
    _refuse_wait(request.app.state.account_throttle.take(account, time.monotonic()))
    return account


def _friend_not_found() -> HTTPException:
    """The one answer for a stranger, a removed friend and an unknown id."""
    return HTTPException(status_code=404, detail="friend not found")


@router.get("/api/friends")
async def get_friends(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    return await _friends_view(db, user)


@router.post("/api/friends/code", status_code=201)
async def create_friend_code(
    response: Response,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Make a new friend code and stop the old one. This is the only response
    that ever contains the code."""
    code = generate_friend_code()
    expires = datetime.now(timezone.utc) + timedelta(hours=FRIEND_CODE_HOURS)
    await run_db(
        db.set_friend_code,
        user.id,
        hash_friend_code(code),
        expires.strftime("%Y-%m-%d %H:%M:%S"),
    )
    response.headers["Cache-Control"] = "no-store"
    logger.info("created friend code for user %s", user.username)
    return {"code": code, "hours": FRIEND_CODE_HOURS}


@router.delete("/api/friends/code")
async def delete_friend_code(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, bool]:
    """Stop the friend code. Idempotent."""
    await run_db(db.delete_friend_code, user.id)
    return {"ok": True}


@router.post("/api/friends/check")
async def check_friend_code(
    payload: FriendCodeIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, str]:
    """The name behind a code, so that the user can confirm the person."""
    account = _count_code_attempt(request, user)
    owner = await run_db(db.get_friend_code_owner, hash_friend_code(payload.code))
    if owner is None:
        raise HTTPException(status_code=404, detail=_BAD_FRIEND_CODE)
    request.app.state.account_throttle.give_back(account)
    if owner.id == user.id:
        raise HTTPException(status_code=409, detail=_FRIEND_REFUSALS["own"])
    return {"username": owner.username}


_BAD_FRIEND_CODE = "this code does not work, ask for a new one"
_FRIEND_REFUSALS: dict[str, str] = {
    "own": "this is your own code, give it to a friend",
    "already": "you are friends already",
    "full": f"one of you has {FRIENDS_MAX} friends, which is the limit",
}


@router.post("/api/friends", status_code=201)
async def add_friend(
    payload: FriendCodeIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    account = _count_code_attempt(request, user)
    result = await run_db(
        db.add_friend, user.id, hash_friend_code(payload.code), date.today()
    )
    if result == "unknown":
        raise HTTPException(status_code=404, detail=_BAD_FRIEND_CODE)
    request.app.state.account_throttle.give_back(account)
    if result != "added":
        raise HTTPException(status_code=409, detail=_FRIEND_REFUSALS[result])
    logger.info("user %s added a friend", user.username)
    return await _friends_view(db, user)


@router.put("/api/friends/{friend_id}")
async def update_friend(
    friend_id: int,
    payload: FriendChoicesIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Change what this user shares with one friend, from now on."""
    if not await run_db(
        db.update_friend_choices, user.id, friend_id, **payload.model_dump()
    ):
        raise _friend_not_found()
    return await _friends_view(db, user)


@router.delete("/api/friends/{friend_id}")
async def remove_friend(
    friend_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """End the friendship for both. The app does not tell the other person."""
    if not await run_db(db.remove_friend, user.id, friend_id):
        raise _friend_not_found()
    logger.info("user %s removed a friend", user.username)
    return await _friends_view(db, user)


async def _push_cheer(
    db: Database, vapid: Vapid, friend_id: int, sender: str, key: str
) -> None:
    subscriptions = await run_db(db.list_subscriptions, friend_id)
    if subscriptions:
        await notifications.send_to_user(
            db, friend_id, subscriptions, f"A cheer from {sender}",
            friends.CHEERS[key], vapid, notif_type="cheer",
        )


@router.post("/api/friends/{friend_id}/cheer")
async def cheer_friend(
    friend_id: int,
    payload: CheerIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Send one cheer to a friend; a second one on the same day is 409."""
    result = await run_db(db.add_cheer, user.id, friend_id, payload.key, date.today())
    if result == "unknown":
        raise _friend_not_found()
    if result == "already":
        raise HTTPException(status_code=409, detail="you sent a cheer today already")
    if result == "push":
        background.add_task(
            _push_cheer, db, request.app.state.vapid, friend_id, user.username, payload.key
        )
    return await _friends_view(db, user)


_MEAL_SHARE_REFUSALS: dict[str, tuple[int, str]] = {
    "paused": (409, "you paused sharing with this friend"),
    "meal": (404, "meal not found"),
    "old": (409, "you can send a meal of today or yesterday only"),
    "already": (409, "you sent this meal already"),
    "full": (409, f"you can send {MEAL_SHARES_PER_DAY} meals a day to one friend"),
}


async def _push_meal_share(
    db: Database, vapid: Vapid, friend_id: int, sender: str
) -> None:
    """The notification never names the meal, because others can read a phone."""
    subscriptions = await run_db(db.list_subscriptions, friend_id)
    if subscriptions:
        await notifications.send_to_user(
            db, friend_id, subscriptions, f"{sender} shared a meal",
            "Open the app to see it.", vapid, notif_type="meal_share",
        )


@router.post("/api/friends/{friend_id}/meal", status_code=201)
async def share_meal(
    friend_id: int,
    payload: MealShareIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    """Send a copy of one meal to a friend who ate it too. The answer does not
    tell what the friend does with it."""
    result = await run_db(
        db.add_meal_share, user.id, friend_id, payload.meal_id, payload.portions, date.today()
    )
    if result == "unknown":
        raise _friend_not_found()
    if result in _MEAL_SHARE_REFUSALS:
        status, detail = _MEAL_SHARE_REFUSALS[result]
        raise HTTPException(status_code=status, detail=detail)
    if result == "push":
        background.add_task(
            _push_meal_share, db, request.app.state.vapid, friend_id, user.username
        )
    return {"ok": True}


@router.get("/api/meal-shares")
async def get_meal_shares(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The meals from friends that wait for an answer of this user."""
    shares = await run_db(db.list_meal_shares, user.id, date.today())
    return {"shares": [asdict(share) for share in shares]}


@router.delete("/api/meal-shares/{share_id}")
async def answer_meal_share(
    share_id: int,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    """Take a meal off the list, after "No thanks" or after the user logged it."""
    if not await run_db(db.answer_meal_share, user.id, share_id):
        raise HTTPException(status_code=404, detail="shared meal not found")
    return {"ok": True}


# ---- health import (R4) --------------------------------------------------


async def _import_key_view(db: Database, user: User) -> dict[str, Any]:
    key = await run_db(db.get_import_key, user.id)
    return {
        "active": key is not None,
        "created_at": key.created_at if key else None,
        "last_used_at": key.last_used_at if key else None,
    }


@router.get("/api/import-key")
async def get_import_key(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    return await _import_key_view(db, user)


@router.post("/api/import-key", status_code=201)
async def create_import_key(
    response: Response,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Make a new import key and stop the old one. This is the only response
    that ever contains the key."""
    key = generate_import_key()
    await run_db(db.set_import_key, user.id, hash_import_key(key))
    response.headers["Cache-Control"] = "no-store"
    logger.info("created import key for user %s", user.username)
    return {**await _import_key_view(db, user), "key": key}


@router.delete("/api/import-key")
async def delete_import_key(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Stop the import key. Imported data stays. Idempotent."""
    await run_db(db.delete_import_key, user.id)
    logger.info("removed import key for user %s", user.username)
    return await _import_key_view(db, user)


async def _read_body(request: Request, most: int) -> bytes:
    """The request body, or 413 as soon as it passes the size limit."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > most:
            raise HTTPException(status_code=413, detail="payload is too large")
    return bytes(body)


def _parse_import(body: bytes, now: datetime) -> tuple[HealthImport, bool]:
    """The parsed payload, and whether it is only a connection test."""
    # Bad UTF-8 and bad JSON are ValueErrors; deep nesting is a RecursionError.
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="body must be JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="body must be a JSON object")
    return health_import.parse_payload(payload, now), payload.get("test") is True


@router.post("/api/health/import")
async def import_health(
    request: Request,
    user: User = Depends(require_import_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    """Store the steps, sleep and workouts a phone sends. Safe to repeat: the
    same payload again changes nothing. The body is read here and not as a
    model, so the key is checked before anything is parsed. A payload with
    ``"test": true`` is checked but not stored."""
    body = await _read_body(request, IMPORT_MAX_BODY_BYTES)
    batch, is_test = await asyncio.to_thread(
        _parse_import, body, datetime.now(timezone.utc)
    )
    if not is_test:
        # The upload can be slow, so the store checks the key once more.
        key_hash = _import_key_hash(request) or ""
        if not await run_db(db.import_health, user.id, key_hash, batch):
            raise HTTPException(status_code=401, detail="invalid import key")
        # Yesterday too: the phone often sends the evening's data after
        # midnight. Only days that already have quests are touched.
        for offset in (1, 0):
            day = (date.today() - timedelta(days=offset)).isoformat()
            rows = await run_db(db.list_quests_for_date, user.id, day)
            if rows:
                await _reconcile_quests(db, user, day, rows)
    logger.info(
        "health import for user %s: %d samples, %d workouts, %d skipped%s",
        user.username,
        len(batch.samples),
        len(batch.workouts),
        batch.skipped,
        " (test)" if is_test else "",
    )
    return {
        "test": is_test,
        "steps": sum(s.kind == "steps" for s in batch.samples),
        "sleep": sum(s.kind == "sleep" for s in batch.samples),
        "exercise": len(batch.workouts),
        "deleted": len(batch.deleted),
        "skipped": batch.skipped,
    }


@router.get("/api/health")
async def get_health(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Imported totals per day for the Journey charts, oldest first."""
    since = (date.today() - timedelta(days=IMPORT_CHART_DAYS - 1)).isoformat()
    steps = await run_db(db.list_health_days, user.id, "steps", since)
    sleep = await run_db(db.list_health_days, user.id, "sleep", since)
    return {
        "steps": [{"date": d.date, "count": d.value} for d in steps],
        "sleep": [{"date": d.date, "minutes": d.value} for d in sleep],
    }


# ---- personal records (R4) -----------------------------------------------


@router.get("/api/records")
async def get_records(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Best values over all history, the active days of recent weeks and the
    current run of active days."""
    today = date.today()
    steps = await run_db(db.list_health_days, user.id, "steps", date.min.isoformat())
    exercise = await run_db(db.list_exercise, user.id)
    rest_days = await run_db(db.list_days_off, user.id)
    facts = await run_db(
        db.momentum_facts, user.id, date.min.isoformat(), today.isoformat()
    )
    days = records.active_days(facts, today)
    best = records.personal_records(steps, exercise, days, rest_days, today)
    return {
        "records": [asdict(record) for record in best],
        "weeks": [asdict(week) for week in records.active_weeks(days, today)],
        "current_streak": records.current_streak(days, rest_days, today),
    }


# ---- rewards ------------------------------------------------------------


@router.get("/api/rewards")
async def get_rewards(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    entries = await run_db(db.list_entries, user.id)
    settings = await run_db(db.get_settings, user.id)
    earned_rows = await run_db(db.list_active_rewards, user.id)
    state = reward_state(entries, settings)
    earned_at_by_percent = {
        row["checkpoint_percent"]: row["earned_at"] for row in earned_rows
    }
    active_checkpoints = []
    for cp in state.active:
        view = _weight_view(cp.threshold_kg, settings.height_cm)
        active_checkpoints.append(
            {
                "percent": cp.percent,
                "threshold_kg": cp.threshold_kg,
                "threshold_lb": view["lb"],
                "threshold_stone": view["stone"],
                "threshold_stone_lb": view["stone_lb"],
                "earned_at": earned_at_by_percent.get(cp.percent),
            }
        )
    nxt = state.next_checkpoint
    if nxt is not None:
        view = _weight_view(nxt[1], settings.height_cm)
        next_checkpoint = {
            "percent": nxt[0],
            "threshold_kg": nxt[1],
            "threshold_lb": view["lb"],
            "threshold_stone": view["stone"],
            "threshold_stone_lb": view["stone_lb"],
        }
    else:
        next_checkpoint = None
    return {
        "active_checkpoints": active_checkpoints,
        "earned_count": state.earned_count,
        "next_checkpoint": next_checkpoint,
        "progress_to_next": state.progress_to_next,
        # The resolved target that drives the thresholds — identical to the
        # summary's target_kg by construction (same resolve_target_kg helper).
        "target_kg": state.target_kg,
    }


# ---- achievements (r2-achievements) --------------------------------------


@router.get("/api/achievements")
async def get_achievements(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """Derived six-milestone state for this user in catalogue order. Never
    persisted — every value derives from one ownership-scoped database
    snapshot (done quests, momentum facts, per-date exercise sums) on read."""
    facts = await run_db(db.achievement_facts, user.id)
    states = achievements.states(facts, ACHIEVEMENTS)
    return {"achievements": [asdict(state) for state in states]}


# ---- the sky -------------------------------------------------------------


class SpotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class TownSearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80)


class TownIn(SpotIn):
    name: str = Field(min_length=1, max_length=80)


async def _sky_view(
    request: Request, name: Optional[str], lat: Optional[float], lon: Optional[float]
) -> dict[str, Any]:
    if lat is None or lon is None:
        return {"place": None, "weather": None}
    found = await request.app.state.weather.at(lat, lon, time.monotonic())
    return {
        "place": {"name": name, "lat": weather.rough(lat), "lon": weather.rough(lon)},
        "weather": asdict(found) if found else None,
    }


@router.get("/api/sky")
async def get_sky(
    request: Request, user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    """The town of the user and its weather."""
    settings = await run_db(db.get_settings, user.id)
    return await _sky_view(request, settings.sky_town, settings.sky_lat, settings.sky_lon)


@router.post("/api/sky/here")
async def sky_here(
    payload: SpotIn, request: Request, user: User = Depends(require_user)
) -> dict[str, Any]:
    """The weather at the location of the phone, which is not saved."""
    _refuse_wait(request.app.state.sky_limit.take(user.id, time.monotonic()))
    return await _sky_view(request, None, payload.lat, payload.lon)


@router.post("/api/sky/towns")
async def sky_towns(
    payload: TownSearchIn, request: Request, user: User = Depends(require_user)
) -> dict[str, Any]:
    """The towns with a name. A POST, because the access log keeps each URL."""
    _refuse_wait(request.app.state.sky_limit.take(user.id, time.monotonic()))
    try:
        towns = await weather.find_towns(payload.name.strip())
    except weather.WeatherError as exc:
        logger.warning("town search failed: %s", exc)
        raise HTTPException(status_code=503, detail="not available") from exc
    return {"towns": [asdict(town) for town in towns]}


@router.put("/api/sky/place")
async def put_sky_place(
    payload: TownIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    _refuse_wait(request.app.state.sky_limit.take(user.id, time.monotonic()))
    lat, lon = weather.rough(payload.lat), weather.rough(payload.lon)
    await run_db(
        db.update_settings, user.id, {"sky_town": payload.name, "sky_lat": lat, "sky_lon": lon}
    )
    return await _sky_view(request, payload.name, lat, lon)


@router.delete("/api/sky/place")
async def delete_sky_place(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    await run_db(
        db.update_settings, user.id, {"sky_town": None, "sky_lat": None, "sky_lon": None}
    )
    return {"place": None, "weather": None}


# ---- settings -----------------------------------------------------------


@router.get("/api/settings")
async def get_settings(
    user: User = Depends(require_user), db: Database = Depends(get_db)
) -> dict[str, Any]:
    settings = await run_db(db.get_settings, user.id)
    return asdict(settings)


@router.put("/api/settings")
async def put_settings(
    payload: SettingsIn,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    before = await run_db(db.list_active_rewards, user.id)
    updates = payload.model_dump(exclude_unset=True)
    # Design AD2 — bidirectional target clearing: saving one target form nulls
    # the other, so the two persisted targets can never diverge. (A null save
    # is a clear operation, not a switch, so it leaves the other target alone.)
    # When both are supplied in one payload, target_weight wins — matching the
    # shared resolver's documented precedence.
    if updates.get("target_weight") is not None:
        updates["target_bmi"] = None
    if updates.get("target_bmi") is not None:
        updates["target_weight"] = None
    if updates:
        await run_db(db.update_settings, user.id, updates)
    after = await run_db(db.list_active_rewards, user.id)
    await _celebrate_if_earned(db, request.app.state.vapid, user.id, before, after)
    settings = await run_db(db.get_settings, user.id)
    return asdict(settings)


# ---- push notifications -------------------------------------------------


@router.get("/api/push/vapid-public-key")
async def vapid_public_key(request: Request) -> dict[str, str]:
    return {"public_key": request.app.state.vapid_public_key}


@router.post("/api/push/subscribe", status_code=201)
async def push_subscribe(
    payload: PushSubscribeIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    subscription = await run_db(
        db.add_subscription, user.id, payload.endpoint, payload.p256dh, payload.auth
    )
    logger.info("subscribed push endpoint %s", payload.endpoint)
    return {"id": subscription.id, "endpoint": subscription.endpoint}


@router.post("/api/push/unsubscribe")
async def push_unsubscribe(
    payload: PushUnsubscribeIn,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, bool]:
    removed = await run_db(db.remove_subscription, user.id, payload.endpoint)
    if removed:
        logger.info("unsubscribed push endpoint %s", payload.endpoint)
    return {"removed": removed}


@router.post("/api/push/test")
async def push_test(
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, int]:
    subscriptions = await run_db(db.list_subscriptions, user.id)
    result = await notifications.send_to_user(
        db,
        user.id,
        subscriptions,
        TEST_NOTIFICATION_TITLE,
        TEST_NOTIFICATION_BODY,
        request.app.state.vapid,
    )
    return {"sent": result.sent, "total": len(subscriptions)}


@router.post("/api/notify/{notif_type}")
async def notify_manual(
    notif_type: str,
    request: Request,
    user: User = Depends(require_user),
    db: Database = Depends(get_db),
) -> dict[str, int]:
    if notif_type not in NOTIFICATION_TYPES:
        raise HTTPException(status_code=404, detail="unknown notification type")
    subscriptions = await run_db(db.list_subscriptions, user.id)
    title, body = notifications.pick_message(notif_type)
    result = await notifications.send_to_user(
        db, user.id, subscriptions, title, body, request.app.state.vapid, notif_type=notif_type
    )
    return {"sent": result.sent, "total": len(subscriptions)}
