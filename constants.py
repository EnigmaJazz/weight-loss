"""Application constants, defaults, and the logger factory.

Module-level mutable state is forbidden elsewhere in this project; this module
is the sanctioned home for cached constants and the one-time logger setup.
"""

import logging
import os
from datetime import time
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

DB_PATH = os.environ.get("WEIGHT_LOSS_DB", str(BASE_DIR / "weight_loss.db"))
VAPID_KEYS_PATH = os.environ.get(
    "WEIGHT_LOSS_VAPID_KEYS", str(BASE_DIR / "vapid_keys.json")
)
# The weather of the sky (weather.py), in seconds.
WEATHER_KEEP_S = 60 * 60
WEATHER_RETRY_S = 10 * 60  # after a fault of the service
WEATHER_TIMEOUT_S = 8
WEATHER_MAX_PLACES = 50  # kept in memory
SKY_REQUESTS_PER_HOUR = 40  # searches and new places, for each user
# The list of packet foods (packet_list.py). Without the file the scan is off.
PACKET_LIST_PATH = os.environ.get(
    "WEIGHT_LOSS_PACKET_LIST", str(BASE_DIR / "packet_list.db")
)
STATIC_DIR = str(BASE_DIR / "static")
INDEX_HTML_PATH = str(BASE_DIR / "static" / "index.html")
SW_PATH = str(BASE_DIR / "static" / "sw.js")

APP_NAME = "Thrivefox"

# The contact that each push service receives. Apple refuses every message
# (403 BadJwtToken) when the domain is not a real form, such as "localhost".
VAPID_SUBJECT = "mailto:thrivefox@example.com"

DEFAULT_SETTINGS: dict[str, object] = {
    "target_weight": None,
    "target_bmi": None,  # BMI goal; resolved to kg on read
    "tip_time": "09:00",
    "reminder_time": "20:00",
    "reminder_weekday": 0,  # Monday=0 ... Sunday=6 (datetime.weekday())
    "exercise_time": "17:00",
    "summary_push": True,  # tell the user on Sunday that the weekly summary is ready
    "start_weight_override": None,
    "height_cm": None,
    "weight_unit": "kg",  # per-user input preference: "kg" | "st-lb"
    "height_unit": "cm",  # per-user input preference: "cm" | "ft-in"
    "target_unit": "kg",  # per-user target input preference: "kg" | "st-lb"
    "weight_display": "lb",  # display preference: "lb" | "st-lb"
    "theme": "system",  # per-user theme: "system" | "light" | "dark"
    "accent": "green",  # per-user accent: "purple" | "teal" | "blue" | "green" | "orange"
    "onboarding_complete": False,  # wizard finished (flag lands Phase 3)
    # Goals & lifestyle (user-onboarding): all optional; lists persist as JSON.
    "primary_goal": None,
    "secondary_goals": [],
    "health_domains": [],
    "activity_level": None,
}

# Goals/lifestyle allowlists (user-onboarding spec): drive server validation
# (routes.py). Mirrored literals land in the SPA with S5b; these constants are
# the normative source, same pattern as EXERCISE_TYPES / HABIT_TYPES.
PRIMARY_GOALS: tuple[str, ...] = (
    "weight_loss",
    "general_health",
    "fitness",
    "wellbeing",
)

ACTIVITY_LEVELS: tuple[str, ...] = (
    "sedentary",
    "light",
    "moderate",
    "active",
)

# Accent colour allowlist (r2b-accent-colour): drives server validation
# (routes.py) exactly like PRIMARY_GOALS. Purple is an explicit user request;
# the curated set rides the existing --accent token system. SPA mirror pinned
# by tests/test_spa_gate.py (app.js literal + FOUC bootstrap) and
# tests/test_palette_lockstep.py (NON_DEFAULT_ACCENTS derivation).
ACCENT_COLORS: tuple[str, ...] = (
    "purple",
    "teal",
    "blue",
    "green",
    "orange",
)

# Notification types and whether each fires daily or weekly (fixed weekday).
# tip/exercise: daily; reminder (weigh-in): weekly on reminder_weekday.
DAILY_NOTIFICATION_TYPES: tuple[str, ...] = ("tip", "exercise")
WEEKLY_NOTIFICATION_TYPES: tuple[str, ...] = ("reminder",)

NOTIFICATION_TYPES: tuple[str, ...] = ("tip", "reminder", "exercise")

# A daily notification names an open quest once in this number of days. The
# exercise notification names only the quests that need movement.
QUEST_MESSAGE_DAYS = 3

# Exercise-type allowlist: drives both server validation (routes.py) and the
# SPA's <select> (kept in sync by the drift-guard test). Mirrors the
# NOTIFICATION_TYPES allowlist pattern.
EXERCISE_TYPES: tuple[str, ...] = ("walk", "run", "gym", "cycling", "swim", "other")

# Habit-type allowlist (habit-logging spec): exactly the four v1 values. Drives
# server validation (routes.py), the SPA's habit check-in UI (mirrored literal
# in static/app.js, pinned by the drift-guard test), and the quest-detection
# mapping in quests.py (S3b derives from this same constant).
HABIT_TYPES: tuple[str, ...] = (
    "water",
    "fruit_veg",
    "home_cooked",
    "sleep_routine",
)

TEST_NOTIFICATION_TITLE = APP_NAME
TEST_NOTIFICATION_BODY = "Test notification — push works!"

# ---- quest recommendation (R3, recommend.py) ----

RECOMMEND_HISTORY_DAYS = 28  # how far back the score looks
RECOMMEND_RELEVANCE_STEP = 0.5  # added per matching goal and per matching domain
RECOMMEND_LOW_FACTOR = 0.5  # rejected category, or a levelled quest often missed
RECOMMEND_REPEAT_FACTOR = 0.7  # a staple quest that was assigned yesterday
# A quest that is not a staple waits this many days. The factor leaves it as
# the last choice, so a day never has too few quests.
RECOMMEND_REST_DAYS = 7
RECOMMEND_REST_FACTOR = 1e-9
RECOMMEND_STAPLE_WEIGHT = 8.0  # keeps the levels of exercise_10 moving
RECOMMEND_REJECTIONS = 3
RECOMMEND_FAILURE_RUN = 3  # misses in a row at one level: one level easier
RECOMMEND_SUCCESS_RUN = 5  # completions in a row at one level: one level harder
RECOMMEND_RATE_ATTEMPTS = 7
RECOMMEND_MIN_COMPLETION_RATE = 0.4

# ---- planned rest (R3, rest.py) ----

REST_DAYS_PER_SPAN = 2  # rest days allowed in any REST_SPAN_DAYS days
REST_SPAN_DAYS = 7
REST_MAX_DAYS_AHEAD = 90
RECOVERY_MISSED_DAYS = 3  # missed days before the recovery quest appears

# ---- light day and quiet day (R6, day_limit.py) ----

MAX_QUEST_EFFORT = 2
LIGHT_DAY_EFFORT = 1  # the highest effort that the app gives on a light day
SHORT_SLEEP_MIN = 6 * 60
# A shorter night is not a night: a watch often records only a part of one.
MIN_NIGHT_MIN = 3 * 60
HARD_EXERCISE_MIN = 45  # yesterday, all types together
RETURN_DAYS = 3  # light days after a gap of RECOVERY_MISSED_DAYS
LIGHT_DAY_ATTEMPTS = 10
LIGHT_DAY_MIN_DONE = 4
# quests.source of a quest that the app swapped out, not the user. It is no
# rejection, and it does not use the one replacement of the day.
QUIET_SOURCE = "quiet"
EASED_SOURCE = "eased"
SWAP_SOURCES: tuple[str, ...] = (QUIET_SOURCE, EASED_SOURCE)
# The user accepted an offer of the coach. It uses the one replacement of the day,
# but it is no rejection of the quest either.
COACH_SOURCE = "coach"
CHOSEN_SOURCE = "chosen"  # the user picked the level of this open quest

# ---- health import (R4, health_import.py) ----

IMPORT_KEY_BYTES = 32
IMPORT_MAX_BODY_BYTES = 10 * 1024 * 1024
IMPORT_MAX_INTERVAL_HOURS = 25  # one day, also when the clocks go back
IMPORT_MAX_STEPS = 200_000  # per record; more is bad data
IMPORT_MIN_WORKOUT_MIN = 5  # a watch also records very short walks
IMPORT_CHART_DAYS = 30
WALK_QUEST_STEPS = 5000
# The walk quest needs steps this recent, so it stops when the phone stops.
WALK_QUEST_ACTIVE_DAYS = 7

# Health Connect ExerciseSessionRecord.EXERCISE_TYPE_* codes, which the export
# app sends as text, and the HealthKit names that the iPhone app sends. A type
# without an entry becomes "other".
IMPORT_EXERCISE_TYPES: dict[str, str] = {
    "8": "cycling",  # biking
    "9": "cycling",  # stationary bike
    "37": "walk",  # hiking
    "56": "run",
    "57": "run",  # treadmill
    "70": "gym",  # strength training
    "73": "swim",  # open water
    "74": "swim",  # pool
    "79": "walk",
    "81": "gym",  # weightlifting
    "walking": "walk",
    "hiking": "walk",
    "running": "run",
    "traditional_strength_training": "gym",
    "functional_strength_training": "gym",
    "core_training": "gym",
    "cycling": "cycling",
    "swimming": "swim",
}
# SleepSessionRecord.STAGE_TYPE_*: awake, out of bed, awake in bed.
IMPORT_SLEEP_AWAKE_STAGES: tuple[str, ...] = ("1", "3", "7")
# The stage names of the iPhone app that are not sleep. "in_bed" is the time
# around the other stages, so it overlaps them.
IMPORT_SLEEP_AWAKE_NAMES: tuple[str, ...] = ("awake", "awake_in_bed", "out_of_bed")
IMPORT_SLEEP_IN_BED = "in_bed"

# ---- friends (R10, friends.py) ----

# No 0, O, 1, I or L: people read a code aloud or copy it by hand.
FRIEND_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
FRIEND_CODE_LENGTH = 8
FRIEND_CODE_HOURS = 24
FRIENDS_MAX = 10
# A shared meal waits this many days for an answer. The daily limit stops a flood.
MEAL_SHARE_DAYS = 2
MEAL_SHARES_PER_DAY = 6

# ---- achievements (r2-achievements) ----

# Achievement catalogue as ordered (key, title) pairs. Order is normative:
# the six behaviour milestones appear in the Journey card in this exact
# order. Pinned by tests/test_achievements.py.
ACHIEVEMENTS: tuple[tuple[str, str], ...] = (
    ("getting_started", "Getting Started"),
    ("moving_forward", "Moving Forward"),
    ("consistency", "Consistency"),
    ("comeback", "Comeback"),
    ("explorer", "Explorer"),
    ("personal_best", "Personal Best"),
)

# ---- collectibles (r2-completion · S4) ----

# Collectible catalogue as ordered (key, title) pairs — six achievement
# families (from ACHIEVEMENTS above), five checkpoints, three meal-day streak
# milestones, two weekly objectives. Pinned by tests/test_collectibles.py.
COLLECTIBLE_CATALOG: tuple[tuple[str, str], ...] = (
    *ACHIEVEMENTS,
    ("checkpoint_10", "10% Checkpoint"),
    ("checkpoint_25", "25% Checkpoint"),
    ("checkpoint_50", "50% Checkpoint"),
    ("checkpoint_75", "75% Checkpoint"),
    ("checkpoint_100", "100% Checkpoint"),
    ("meal_7", "7-Day Meal Streak"),
    ("meal_30", "30-Day Meal Streak"),
    ("meal_100", "100-Day Meal Streak"),
    ("weekly_quests", "Weekly Quests"),
    ("weekly_good_days", "Weekly Good Days"),
)

# ---- XP level curve (r1-quests-xp) ----

# Level curve (xp-progression spec): level 1 starts at 0 XP and advancing from
# level n costs LEVEL_XP_PER_LEVEL + (n-1)*LEVEL_XP_STEP, so level L starts at
# T(L) = 25*(L-1)*(L+2) XP (cumulative). Pinned by tests/test_xp.py.
LEVEL_XP_PER_LEVEL = 100
LEVEL_XP_STEP = 50

# Title bands as ascending (min_level, title) pairs: the last band whose
# minimum is not above the level wins (1-4 Sprout, 5-9 Explorer, 10-19
# Adventurer, 20-29 Champion, 30+ Legend). Pinned by tests/test_xp.py.
LEVEL_TITLES: tuple[tuple[int, str], ...] = (
    (1, "Sprout"),
    (5, "Explorer"),
    (10, "Adventurer"),
    (20, "Champion"),
    (30, "Legend"),
)

SCHEDULER_INTERVAL_SECONDS = 60

# The island shows the plants of this many Great Days (momentum.daily_plants).
# static/app.js GARDEN_SPOTS has one place for each.
DAILY_PLANT_SPOTS = 7

# ---- authentication (user-accounts-auth) ----

# scrypt password-hashing parameters (memory-hard, stdlib-only).
SCRIPT_N = 2**14
SCRIPT_R = 8
SCRIPT_P = 1
SCRIPT_DKLEN = 32  # derived key length in bytes

# Session token: random urlsafe secret, never persisted in plaintext.
SESSION_TOKEN_BYTES = 32

# Session cookie: 30-day TTL, matched by the DB row's expires_at.
SESSION_EXPIRY_SECONDS = 30 * 24 * 60 * 60
SESSION_COOKIE_NAME = "session"
SESSION_COOKIE_PATH = "/"
SESSION_COOKIE_SAMESITE = "lax"
# Secure is configurable via env: local development runs plain HTTP, where a
# Secure cookie would never be sent back. Set WEIGHT_LOSS_COOKIE_SECURE=true
# behind TLS.
SESSION_COOKIE_SECURE = (
    os.environ.get("WEIGHT_LOSS_COOKIE_SECURE", "").lower() in ("1", "true", "yes")
)

# ---- public access ----

# A new account needs this code. Without a code nobody can register.
INVITE_CODE = os.environ.get("WEIGHT_LOSS_INVITE_CODE", "").strip()

# Attempts at login, registration and password reset before a client must wait.
THROTTLE_FREE_PER_ACCOUNT = 5
THROTTLE_FREE_PER_ADDRESS = 20  # a household can share one address
THROTTLE_FIRST_WAIT_S = 30
THROTTLE_MAX_WAIT_S = 15 * 60
THROTTLE_FORGET_S = 24 * 60 * 60
THROTTLE_MAX_KEYS = 10_000

# ---- natural-language logging (R5, nl_log.py) ----

# The base address of an OpenAI-compatible server, for example
# http://127.0.0.1:18600/v1. It receives the text of every user, so it must be
# on this computer. Without an address the feature is off.
AI_URL = os.environ.get("WEIGHT_LOSS_AI_URL", "").strip().rstrip("/")

NL_MAX_TEXT = 300
NL_MAX_ENTRIES = 8
NL_MAX_TOKENS = 1200  # enough for NL_MAX_ENTRIES entries
NL_TIMEOUT_S = 20.0  # includes the wait for the requests of other users
NL_REQUESTS_PER_HOUR = 30  # per user
NL_MAX_MINUTES = 24 * 60
NL_MAX_KCAL = 10_000
NL_MIN_WEIGHT_KG = 20.0
NL_MAX_WEIGHT_KG = 400.0
# A proposed habit needs one of these in the text: the model adds habits.
NL_HABIT_WORDS: dict[str, str] = {
    "water": r"water|hydrat",
    "fruit_veg": r"fruit|veg|salad|apple|banana|berr(y|ies)|five a day|5 a day",
    "home_cooked": r"cook|home[- ]?made|made",
    "sleep_routine": r"sleep|slept|\bbed",
}
MEAL_DESCRIPTION_MAX = NL_MAX_TEXT
SAVED_MEAL_NAME_MAX = 60
SAVED_MEALS_MAX = 50  # per user

# ---- the coach (R6, coach.py) ----

COACH_MAX_TEXT = 300
COACH_MAX_REPLY = 220
COACH_MAX_TOKENS = 200
COACH_TIMEOUT_S = 18.0  # app.js shows the help numbers after 20 s at the latest
COACH_REQUESTS_PER_HOUR = 20  # per user; the word list has no limit

# ---- the weekly summary (R5, weekly_summary.py) ----

SUMMARY_READY = time(18, 30)  # on Sunday, server time
SUMMARY_MIN_DAYS = 3  # fewer days with entries give a fixed text; also for averages
SUMMARY_SHORT_SLEEP_MIN = 390  # an average under 6.5 hours gets a kind fixed sentence
SUMMARY_MAX_TEMPLATE = 320
SUMMARY_MAX_TOKENS = 200
SUMMARY_TIMEOUT_S = 60.0  # nobody waits for it; a recipe photo can hold the model
SUMMARY_ATTEMPTS = 2

# ---- the shop (shop.py) ----

# The owner opens the shop with WEIGHT_LOSS_SHOP=1. Until then nobody sees it.
SHOP_OPEN = os.environ.get("WEIGHT_LOSS_SHOP", "").strip() == "1"

# New animals and new things for the shop come in batches. Everything up to this
# number is in the app; the owner releases the next batch with a higher number.
_BATCH = os.environ.get("WEIGHT_LOSS_CONTENT_BATCH", "").strip()
CONTENT_BATCH = int(_BATCH) if _BATCH.isdecimal() else 1

# ---- dictation (dictation.py) ----

# The path of the voxtype program, for example /usr/bin/voxtype. It turns speech
# into text on this computer. Without a path the feature is off.
DICTATION_PROGRAM = os.environ.get("WEIGHT_LOSS_DICTATION_PROGRAM", "").strip()
DICTATION_SAMPLE_RATE = 16_000
# app.js stops after 30 s; two bytes for each sample, and one second to spare.
DICTATION_MAX_BYTES = 31 * DICTATION_SAMPLE_RATE * 2
DICTATION_TIMEOUT_S = 30.0  # a clip takes about 2 s
DICTATION_REQUESTS_PER_HOUR = 60  # per user

# ---- photos of a recipe (recipe.py) or a plate (plate.py) ----

# app.js makes the photo smaller before it sends it.
PHOTO_MAX_BYTES = 2_000_000
PHOTO_MAX_SIDE = 2000  # pixels
PHOTO_TIMEOUT_S = 90.0  # a long recipe takes about 25 s
PHOTO_REQUESTS_PER_HOUR = 10  # per user, for both kinds together
RECIPE_MAX_INGREDIENTS = 30
RECIPE_MAX_TOKENS = 2500
RECIPE_MAX_GRAMS = 20_000
RECIPE_MAX_KCAL_PER_100G = 900  # pure fat
RECIPE_NEAR_KCAL_PER_100G = 1300  # the model often says 920 for oil; more than this is no answer
RECIPE_MAX_SERVINGS = 100
# The Python of an environment with rapidocr (recipe_ocr.py). It finds the text
# lines in a recipe photo on this computer.
RECIPE_OCR_PYTHON = os.environ.get("WEIGHT_LOSS_RECIPE_OCR_PYTHON", "").strip()
RECIPE_OCR_TIMEOUT_S = 60.0  # a page takes about 12 s
# Small print needs a larger photo than a plate does.
RECIPE_PHOTO_MAX_BYTES = 6_000_000
RECIPE_PHOTO_MAX_SIDE = 3000  # pixels
RECIPE_READ_TIMEOUT_S = 240.0  # for the two readings; the longest test took 39 s
RECIPE_KEEP_S = 24 * 60 * 60.0  # how long a result stays in memory
# An open app asks each 4 s. A result that nobody collected gets a notification.
RECIPE_NOTICE_WAIT_S = 10.0
RECIPE_MAX_LINES = 400  # text lines on one page
RECIPE_MAX_LISTED = 60  # ingredients that the two readings keep
RECIPE_MAX_LINE_FOODS = 8  # foods in one line of the ingredients
RECIPE_CROP_LINES = 14  # the model reads large text well and small text badly
RECIPE_MAX_SPLIT_WORDS = 200  # the comparison becomes slow above this
PLATE_MAX_FOODS = 12
PLATE_MAX_TOKENS = 1000
PLATE_MAX_GRAMS = 5000

# ---- packets with a barcode (packets.py) ----

PACKET_NAME_MAX = 60  # as SAVED_MEAL_NAME_MAX, because the name fills that field
PACKET_MAX_AMOUNT = 20_000  # g or ml; also the most of one nutrient in a meal

# ---- email password reset (password-reset) ----

# One-time reset token: random urlsafe secret; only its SHA-256 hash is stored.
RESET_TOKEN_BYTES = 32
RESET_TOKEN_EXPIRY_SECONDS = 30 * 60  # the emailed link expires after 30 minutes


def _env_int(name: str, default: int) -> int:
    """Parse an integer env var, falling back to ``default`` on garbage — an
    operator typo must never crash the app at import time."""
    raw = os.environ.get(name, "")
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# SMTP delivery for password-reset emails (stdlib smtplib). Credentials come
# from the operator's environment, never from the repo:
#   WEIGHT_LOSS_SMTP_HOST  (default smtp.gmail.com)
#   WEIGHT_LOSS_SMTP_PORT  (default 587, STARTTLS)
#   WEIGHT_LOSS_SMTP_USER  (e.g. a Gmail address)
#   WEIGHT_LOSS_SMTP_PASS  (a Gmail App Password — NOT the account password)
#   WEIGHT_LOSS_SMTP_FROM  (defaults to SMTP_USER)
# When SMTP_USER/PASS are unset the app falls back to logging the reset link
# (dev mode) instead of failing.
SMTP_HOST = os.environ.get("WEIGHT_LOSS_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _env_int("WEIGHT_LOSS_SMTP_PORT", 587)
SMTP_USER = os.environ.get("WEIGHT_LOSS_SMTP_USER", "")
SMTP_PASS = os.environ.get("WEIGHT_LOSS_SMTP_PASS", "")
SMTP_FROM = os.environ.get("WEIGHT_LOSS_SMTP_FROM", "")

# Public base URL embedded in password-reset links (trailing slash stripped).
PUBLIC_URL = os.environ.get(
    "WEIGHT_LOSS_PUBLIC_URL", "http://localhost:8000"
).rstrip("/")


_logger_configured = False


def get_logger(name: str) -> logging.Logger:
    """Return a project-scoped logger, configuring the root once."""
    global _logger_configured
    if not _logger_configured:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
        _logger_configured = True
    return logging.getLogger(f"weight_loss.{name}")
