"""SQLite storage layer: schema, connection handling, row -> dataclass mapping."""

import asyncio
import contextlib
import json
import sqlite3
import threading
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from itertools import takewhile
from typing import Any, Callable, Iterable, Iterator, Literal, Optional, Sequence

from constants import (
    CHOSEN_SOURCE,
    DEFAULT_SETTINGS,
    FRIENDS_MAX,
    MEAL_SHARE_DAYS,
    MEAL_SHARES_PER_DAY,
    MIN_NIGHT_MIN,
    SAVED_MEAL_NAME_MAX,
    HABIT_TYPES,
    QUIET_SOURCE,
    SAVED_MEALS_MAX,
    SUMMARY_MIN_DAYS,
    SWAP_SOURCES,
    WALK_QUEST_ACTIVE_DAYS,
    get_logger,
)
from models import (
    AchievementFacts,
    AchievementQuestFact,
    AppSettings,
    CollectibleFacts,
    DayTotal,
    DoneQuests,
    ExerciseDayFacts,
    ExerciseEntry,
    FriendChoices,
    FriendLink,
    HabitEntry,
    HealthImport,
    HealthSample,
    ImportedWorkout,
    ImportKey,
    MealEntry,
    MomentumDayFacts,
    MoodEntry,
    Nutrients,
    PushSubscription,
    Quest,
    QuestDetectionFacts,
    ResetToken,
    SavedMeal,
    Session,
    SharedMeal,
    ShopItem,
    ShopPurchase,
    SummaryFacts,
    User,
    WeeklySnapshot,
    WeeklyState,
    WeightEntry,
)
from nutrients import after_edit, from_text, to_text
from rewards import reward_state
import records
import rest
import shop
import weekly

logger = get_logger("database")

# Sentinel owner for legacy single-user rows: 0 is not a real user id (users
# ids start at 1; legacy pre-auth rows are discarded during migration.

# One statement per element: init_schema runs each inside the explicit
# transaction (BEGIN) instead of executescript, which would implicitly COMMIT
# the open transaction and break the all-or-nothing boundary.
SCHEMA_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE IF EXISTS reward_events;",
    # Every data table is owned by a user (user_id). Legacy single-user rows
    # are DISCARDED during migration (maintainer decision) — no backfill.
    """
    CREATE TABLE IF NOT EXISTS weight_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        date TEXT NOT NULL,
        time TEXT,
        weight_kg REAL NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (user_id, date)
    );
    """,
    # Activity logging: multiple entries per user per date are allowed, so no
    # per-date uniqueness. created_at is always passed explicitly by the insert
    # methods (_local_now()); the DEFAULT is only a schema-level fallback.
    """
    CREATE TABLE IF NOT EXISTS exercise_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        time TEXT,
        exercise_type TEXT NOT NULL,
        duration_min INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS meal_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        time TEXT,
        calories REAL NOT NULL,
        description TEXT,
        nutrients TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # Meals that a user repeats. ``name_key`` is saved_meals.meal_key(name).
    """
    CREATE TABLE IF NOT EXISTS saved_meals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        name_key TEXT NOT NULL,
        calories REAL NOT NULL,
        nutrients TEXT,
        UNIQUE (user_id, name_key)
    );
    """,
    # Mood and habit logging (r1-quests-xp S3a): multiple entries per user
    # per date are allowed (like exercise/meal), so no per-date uniqueness.
    # Range/allowlist validation (mood 1-5, HABIT_TYPES) lives in routes.py,
    # matching the exercise/meal template.
    """
    CREATE TABLE IF NOT EXISTS mood_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        time TEXT,
        mood INTEGER NOT NULL,
        note TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS habit_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        time TEXT,
        habit_type TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS push_subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        endpoint TEXT NOT NULL UNIQUE,
        p256dh TEXT NOT NULL,
        auth TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS active_rewards (
        user_id INTEGER NOT NULL,
        checkpoint_percent INTEGER NOT NULL,
        threshold_kg REAL NOT NULL,
        earned_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, checkpoint_percent)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS notifications_sent (
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        type TEXT NOT NULL,
        sent_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, date, type)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        user_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (user_id, key)
    );
    """,
    "DELETE FROM settings WHERE key = 'milestone_step_kg';",
    # Weekly objectives (r2-completion S2): a per-user activation stamp (one
    # row, first read wins) and exactly-once 40-XP awards keyed by
    # (user_id, week_start, goal). The name is NOT reward_events — that table
    # is DROPPED by SCHEMA_STATEMENTS on every init and never used.
    """
    CREATE TABLE IF NOT EXISTS weekly_activation (
        user_id INTEGER PRIMARY KEY,
        activated_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS weekly_awards (
        user_id INTEGER NOT NULL,
        week_start TEXT NOT NULL,
        goal TEXT NOT NULL CHECK (goal IN ('quests', 'good_days')),
        xp_awarded INTEGER NOT NULL CHECK (xp_awarded = 40),
        awarded_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, week_start, goal)
    );
    """,
    # Daily quests (r1-quests-xp): per-user rows with NO per-date uniqueness —
    # a replacement adds a row, and another user MAY hold the same key+date.
    # Status transitions are validated in quests.py, not by the schema.
    """
    CREATE TABLE IF NOT EXISTS quests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        quest_key TEXT NOT NULL,
        domain TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        xp_value INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'open'
            CHECK (status IN ('open', 'done', 'skipped', 'replaced')),
        difficulty TEXT NOT NULL,
        source TEXT NOT NULL,
        completed_at TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """,
    # Planned rest days (R3): one row per user and date. The range and limit
    # rules live in rest.py.
    """
    CREATE TABLE IF NOT EXISTS rest_days (
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (user_id, date)
    );
    """,
    # Quiet days (R6): the user is unwell or has a hard day. The reason is never
    # stored. They have no limit, so they are apart from rest_days.
    """
    CREATE TABLE IF NOT EXISTS quiet_days (
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        PRIMARY KEY (user_id, date)
    );
    """,
    # Health import (R4). health_samples holds steps and sleep; the times are
    # epoch seconds. imported_workouts links a phone workout to its
    # exercise_entries row; ``edited`` is 1 once the user has saved that row in
    # the app. The link stays when the user deletes the row, so
    # a resend does not bring it back.
    """
    CREATE TABLE IF NOT EXISTS import_keys (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        key_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        last_used_at TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS health_samples (
        user_id INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('steps', 'sleep')),
        start_s INTEGER NOT NULL,
        end_s INTEGER NOT NULL,
        date TEXT NOT NULL,
        value INTEGER NOT NULL,
        record_id TEXT,
        PRIMARY KEY (user_id, kind, start_s)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_health_samples_date"
    " ON health_samples(user_id, kind, date);",
    "CREATE INDEX IF NOT EXISTS idx_health_samples_record"
    " ON health_samples(user_id, record_id) WHERE record_id IS NOT NULL;",
    """
    CREATE TABLE IF NOT EXISTS imported_workouts (
        user_id INTEGER NOT NULL,
        source_key TEXT NOT NULL,
        entry_id INTEGER NOT NULL,
        start_s INTEGER NOT NULL,
        end_s INTEGER NOT NULL,
        edited INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, source_key)
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_imported_workouts_start"
    " ON imported_workouts(user_id, start_s);",
    # ---- identity tables (user-accounts-auth) ----
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        salt TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        email TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        expires_at TEXT NOT NULL
    );
    """,
    # ---- friends (R10) ----
    # One code for each host. A friendship is two rows, one for each side, and a
    # row holds the choices of ``user_id`` about ``friend_id``. A cheer from
    # ``user_id`` to ``friend_id`` replaces the one of an earlier day.
    """
    CREATE TABLE IF NOT EXISTS friend_codes (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        code_hash TEXT NOT NULL UNIQUE,
        expires_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS friends (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        friend_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        since TEXT NOT NULL,
        share_activity INTEGER NOT NULL DEFAULT 0,
        paused INTEGER NOT NULL DEFAULT 0,
        cheer_push INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (user_id, friend_id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS cheers (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        friend_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        cheer_key TEXT NOT NULL,
        date TEXT NOT NULL,
        PRIMARY KEY (user_id, friend_id)
    );
    """,
    # A copy of one meal from ``user_id`` for ``friend_id``. An answered row stays
    # until it expires, so that the same meal cannot come again. If the sender
    # deletes the entry, ``meal_id`` is NULL: the copy is gone, but it still counts
    # for the daily limit.
    """
    CREATE TABLE IF NOT EXISTS meal_shares (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        friend_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        meal_id INTEGER REFERENCES meal_entries(id) ON DELETE SET NULL,
        name TEXT NOT NULL,
        calories REAL NOT NULL,
        date TEXT NOT NULL,
        time TEXT,
        sent_on TEXT NOT NULL,
        answered INTEGER NOT NULL DEFAULT 0,
        UNIQUE (meal_id, friend_id)
    );
    """,
    # The model's text for one week, with names in place of numbers (R5).
    """
    CREATE TABLE IF NOT EXISTS weekly_summaries (
        user_id INTEGER NOT NULL,
        week_start TEXT NOT NULL,
        template TEXT NOT NULL,
        PRIMARY KEY (user_id, week_start)
    );
    """,
    # The album of the valley (R7): the first visit of each animal, at most one
    # new animal on a day.
    """
    CREATE TABLE IF NOT EXISTS valley_visits (
        user_id INTEGER NOT NULL,
        animal TEXT NOT NULL,
        seen_on TEXT NOT NULL,
        PRIMARY KEY (user_id, animal),
        UNIQUE (user_id, seen_on)
    );
    """,
    # What a user bought with acorns (R7), and the price of that day.
    """
    CREATE TABLE IF NOT EXISTS shop_purchases (
        user_id INTEGER NOT NULL,
        item TEXT NOT NULL,
        price INTEGER NOT NULL,
        in_use INTEGER NOT NULL DEFAULT 1,
        bought_at TEXT NOT NULL,
        PRIMARY KEY (user_id, item)
    );
    """,
    # ---- email password reset (password-reset) ----
    """
    CREATE TABLE IF NOT EXISTS reset_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        expires_at TEXT NOT NULL
    );
    """,
)

# Legacy (pre-auth) tables whose UNIQUE/PK constraints cannot be changed in
# place: rebuild via create `_new` -> discard rows -> drop old -> rename, all
# inside the caller's transaction. Legacy pre-auth rows are DISCARDED (they
# were smoke-test artifacts, not real per-user data); every new account starts
# fresh and sets its own target/height/schedules. The four table rebuilds
# mirror the target schema; push_subscriptions only needs the column
# (its endpoint stays globally UNIQUE) and is handled separately.
LEGACY_TABLE_REBUILDS: tuple[tuple[str, str, str], ...] = (
    (
        "weight_entries",
        """
        CREATE TABLE weight_entries_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            weight_kg REAL NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (user_id, date)
        );
        """,
        "",  # legacy rows discarded — no copy
    ),
    (
        "active_rewards",
        """
        CREATE TABLE active_rewards_new (
            user_id INTEGER NOT NULL,
            checkpoint_percent INTEGER NOT NULL,
            threshold_kg REAL NOT NULL,
            earned_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (user_id, checkpoint_percent)
        );
        """,
        "",  # legacy rows discarded — no copy
    ),
    (
        "notifications_sent",
        """
        CREATE TABLE notifications_sent_new (
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            type TEXT NOT NULL,
            sent_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (user_id, date, type)
        );
        """,
        "",  # legacy rows discarded — no copy
    ),
    (
        "settings",
        """
        CREATE TABLE settings_new (
            user_id INTEGER NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (user_id, key)
        );
        """,
        "",  # legacy rows discarded — no copy
    ),
)


class DuplicateUsernameError(Exception):
    """Raised when create_user hits the username UNIQUE constraint."""


class DuplicateEmailError(Exception):
    """Raised when a user/email insert or update hits the email UNIQUE index.

    Account recovery is only safe when an email belongs to exactly one account:
    a shared address would let one owner reset the other's password.
    """


class DuplicateDateError(Exception):
    """Raised when update_entry moves an entry onto a date that already has
    another entry for the same user (one entry per user per date)."""


class Database:
    """Thin wrapper around one SQLite connection, serialized by a lock.

    Lives on ``app.state.db``. All methods are synchronous; callers on the
    request path must wrap them with :func:`run_db` to stay async. Every
    user-owned query takes ``user_id`` as its first parameter so no call site
    can accidentally operate across users.
    """

    def __init__(self, db_path: str) -> None:
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.isolation_level = None
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.RLock()
        logger.info("opened database at %s", db_path)

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    @contextlib.contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self.conn.execute("BEGIN")
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    def init_schema(self) -> None:
        with self._tx() as conn:
            for statement in SCHEMA_STATEMENTS:
                conn.execute(statement)
            self._migrate_legacy_schema(conn)
            self._migrate_users_schema(conn)
            self._migrate_activity_time(conn)
            self._migrate_meal_description(conn)
            self._migrate_meal_nutrients(conn)

    def _migrate_users_schema(self, conn: sqlite3.Connection) -> None:
        """Add the users.email column and its partial UNIQUE index to databases
        created before password-reset support. Idempotent: fresh schemas already
        carry the column, so the ALTER runs at most once; the index is
        create-if-missing. Runs inside the caller's transaction."""
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        if "email" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        # Partial index: non-NULL emails must be unique (account recovery is
        # only safe with exclusive email ownership); NULLs stay unlimited so
        # accounts that never set an email are unaffected.
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email"
            " ON users(email) WHERE email IS NOT NULL"
        )

    def _migrate_activity_time(self, conn: sqlite3.Connection) -> None:
        """Add the nullable activity ``time`` column to databases created before
        time-of-day support. Idempotent: fresh schemas already carry it, so each
        ALTER runs at most once. Runs inside the caller's transaction."""
        for table in ("weight_entries", "exercise_entries", "meal_entries"):
            columns = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            if "time" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN time TEXT")

    def _migrate_meal_description(self, conn: sqlite3.Connection) -> None:
        """Add the nullable meal ``description`` column to databases created
        before natural-language logging. Idempotent, like the ``time`` column."""
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(meal_entries)").fetchall()
        }
        if "description" not in columns:
            conn.execute("ALTER TABLE meal_entries ADD COLUMN description TEXT")

    def _migrate_meal_nutrients(self, conn: sqlite3.Connection) -> None:
        """Add the nullable ``nutrients`` column (JSON, nutrients.py) to databases
        created before it. Idempotent, like the ``time`` column."""
        for table in ("meal_entries", "saved_meals"):
            columns = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            if "nutrients" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN nutrients TEXT")

    def _migrate_legacy_schema(self, conn: sqlite3.Connection) -> None:
        """Rebuild pre-auth tables in place, DISCARDING legacy data. Runs
        inside the caller's transaction (all-or-nothing);
        idempotent — a migrated or fresh schema is left untouched."""
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(weight_entries)").fetchall()
        }
        if "user_id" in columns:
            return
        for table, create_sql, copy_sql in LEGACY_TABLE_REBUILDS:
            conn.execute(f"DROP TABLE IF EXISTS {table}_new")
            conn.execute(create_sql)
            if copy_sql:
                conn.execute(copy_sql)
            conn.execute(f"DROP TABLE {table}")
            conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
        conn.execute(
            "ALTER TABLE push_subscriptions"
            " ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0"
        )
        # Legacy pre-auth subscription rows have no owner and are discarded.
        conn.execute("DELETE FROM push_subscriptions WHERE user_id = 0")

    # ---- weight entries ----

    def list_entries(self, user_id: int) -> list[WeightEntry]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, time, weight_kg, created_at"
                " FROM weight_entries WHERE user_id = ? ORDER BY date DESC",
                (user_id,),
            ).fetchall()
        return [_weight_from_row(row) for row in rows]

    def get_entry_by_date(self, user_id: int, date: str) -> Optional[WeightEntry]:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, date, time, weight_kg, created_at"
                " FROM weight_entries WHERE user_id = ? AND date = ?",
                (user_id, date),
            ).fetchone()
        return _weight_from_row(row) if row is not None else None

    def upsert_entry(
        self, user_id: int, date: str, weight_kg: float, time: Optional[str] = None
    ) -> WeightEntry:
        with self._tx() as conn:
            entry = self._upsert_entry_conn(conn, user_id, date, weight_kg, time)
            self._reconcile_active_rewards(conn, user_id)
        return entry

    def _upsert_entry_conn(
        self,
        conn: sqlite3.Connection,
        user_id: int,
        date: str,
        weight_kg: float,
        time: Optional[str],
    ) -> WeightEntry:
        """Insert-or-update one weight row using the caller's transaction; the
        UNIQUE(user_id, date) constraint makes re-POSTing the same date
        idempotent. Shared by upsert_entry and complete_onboarding."""
        conn.execute(
            "INSERT INTO weight_entries (user_id, date, time, weight_kg, created_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id, date) DO UPDATE SET"
            " weight_kg = excluded.weight_kg, time = excluded.time",
            (user_id, date, time, weight_kg, _local_now()),
        )
        row = conn.execute(
            "SELECT id, date, time, weight_kg, created_at"
            " FROM weight_entries WHERE user_id = ? AND date = ?",
            (user_id, date),
        ).fetchone()
        if row is None:
            raise RuntimeError("upsert produced no row")
        return _weight_from_row(row)

    def update_entry(
        self,
        user_id: int,
        entry_id: int,
        date: str,
        weight_kg: float,
        time: Optional[str] = None,
    ) -> Optional[WeightEntry]:
        # Ownership is checked first so a cross-user id surfaces as 404 even
        # when the new date is taken by the caller's own entries (no info
        # leak); the date-conflict check runs second so moving onto another
        # entry's date raises instead of silently overwriting that day. The
        # UNIQUE(user_id, date) constraint backs both checks atomically.
        with self._tx() as conn:
            owned = conn.execute(
                "SELECT id FROM weight_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            ).fetchone()
            if owned is None:
                return None
            conflict = conn.execute(
                "SELECT id FROM weight_entries"
                " WHERE user_id = ? AND date = ? AND id != ?",
                (user_id, date, entry_id),
            ).fetchone()
            if conflict is not None:
                raise DuplicateDateError(date)
            conn.execute(
                "UPDATE weight_entries SET date = ?, weight_kg = ?, time = ?"
                " WHERE id = ? AND user_id = ?",
                (date, weight_kg, time, entry_id, user_id),
            )
            row = conn.execute(
                "SELECT id, date, time, weight_kg, created_at"
                " FROM weight_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            ).fetchone()
            self._reconcile_active_rewards(conn, user_id)
        if row is None:
            raise RuntimeError("update produced no row")
        return _weight_from_row(row)

    def delete_entry(self, user_id: int, entry_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM weight_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            deleted = cursor.rowcount > 0
            self._reconcile_active_rewards(conn, user_id)
            return deleted

    # ---- exercise entries (activity logging) ----

    def list_exercise(self, user_id: int) -> list[ExerciseEntry]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, time, exercise_type, duration_min, created_at"
                " FROM exercise_entries WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [_exercise_from_row(row) for row in rows]

    def insert_exercise(
        self,
        user_id: int,
        date: str,
        exercise_type: str,
        duration_min: int,
        time: Optional[str] = None,
    ) -> ExerciseEntry:
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT INTO exercise_entries"
                " (user_id, date, time, exercise_type, duration_min, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, date, time, exercise_type, duration_min, _local_now()),
            )
            row = conn.execute(
                "SELECT id, date, time, exercise_type, duration_min, created_at"
                " FROM exercise_entries WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("exercise insert produced no row")
        return _exercise_from_row(row)

    def delete_exercise(self, user_id: int, entry_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM exercise_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            return cursor.rowcount > 0

    def update_exercise(
        self,
        user_id: int,
        entry_id: int,
        date: str,
        time: Optional[str],
        exercise_type: str,
        duration_min: int,
    ) -> Optional[ExerciseEntry]:
        # Ownership check inside the UPDATE: a cross-user id updates nothing.
        with self._tx() as conn:
            conn.execute(
                "UPDATE exercise_entries"
                " SET date = ?, time = ?, exercise_type = ?, duration_min = ?"
                " WHERE id = ? AND user_id = ?",
                (date, time, exercise_type, duration_min, entry_id, user_id),
            )
            conn.execute(
                "UPDATE imported_workouts SET edited = 1"
                " WHERE entry_id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            row = conn.execute(
                "SELECT id, date, time, exercise_type, duration_min, created_at"
                " FROM exercise_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return _exercise_from_row(row)

    # ---- meal entries (activity logging) ----

    def list_meals(self, user_id: int) -> list[MealEntry]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, time, calories, description, nutrients, created_at"
                " FROM meal_entries WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [_meal_from_row(row) for row in rows]

    def insert_meal(
        self,
        user_id: int,
        date: str,
        calories: float,
        time: Optional[str] = None,
        description: Optional[str] = None,
        nutrients: Optional[Nutrients] = None,
    ) -> MealEntry:
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT INTO meal_entries"
                " (user_id, date, time, calories, description, nutrients, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, date, time, calories, description, to_text(nutrients), _local_now()),
            )
            row = conn.execute(
                "SELECT id, date, time, calories, description, nutrients, created_at"
                " FROM meal_entries WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("meal insert produced no row")
        return _meal_from_row(row)

    def delete_meal(self, user_id: int, entry_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM meal_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            return cursor.rowcount > 0

    def update_meal(
        self,
        user_id: int,
        entry_id: int,
        date: str,
        time: Optional[str],
        calories: float,
        description: Optional[str] = None,
        keep_description: bool = True,
    ) -> Optional[MealEntry]:
        """Change a meal. Its nutrients follow the new amount (nutrients.after_edit)."""
        # Ownership check in both statements: a cross-user id finds nothing.
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, date, time, calories, description, nutrients, created_at"
                " FROM meal_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            ).fetchone()
            if row is None:
                return None
            old = _meal_from_row(row)
            new = replace(
                old,
                date=date,
                time=time,
                calories=calories,
                description=old.description if keep_description else description,
            )
            new.nutrients = after_edit(old, calories, new.description)
            conn.execute(
                "UPDATE meal_entries"
                " SET date = ?, time = ?, calories = ?, description = ?, nutrients = ?"
                " WHERE id = ? AND user_id = ?",
                (date, time, calories, new.description, to_text(new.nutrients), entry_id, user_id),
            )
        return new

    # ---- saved meals ----

    def list_saved_meals(self, user_id: int) -> list[SavedMeal]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, name, calories, nutrients FROM saved_meals"
                " WHERE user_id = ? ORDER BY name_key",
                (user_id,),
            ).fetchall()
        return [_saved_meal_from_row(row) for row in rows]

    def save_meal(
        self,
        user_id: int,
        name: str,
        name_key: str,
        calories: float,
        nutrients: Optional[Nutrients] = None,
    ) -> Optional[SavedMeal]:
        """Add a saved meal, or give the one with this key the new name, calories
        and nutrients. None means that the user has no room for another one."""
        with self._tx() as conn:
            others = conn.execute(
                "SELECT COUNT(*) FROM saved_meals WHERE user_id = ? AND name_key != ?",
                (user_id, name_key),
            ).fetchone()[0]
            if others >= SAVED_MEALS_MAX:
                return None
            row = conn.execute(
                "INSERT INTO saved_meals (user_id, name, name_key, calories, nutrients)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (user_id, name_key)"
                " DO UPDATE SET name = excluded.name, calories = excluded.calories,"
                " nutrients = excluded.nutrients"
                " RETURNING id, name, calories, nutrients",
                (user_id, name, name_key, calories, to_text(nutrients)),
            ).fetchone()
        return _saved_meal_from_row(row)

    def delete_saved_meal(self, user_id: int, meal_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM saved_meals WHERE id = ? AND user_id = ?",
                (meal_id, user_id),
            )
            return cursor.rowcount > 0

    # ---- mood entries (r1-quests-xp S3a) ----

    def list_mood_entries(self, user_id: int) -> list[MoodEntry]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, time, mood, note, created_at"
                " FROM mood_entries WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [_mood_from_row(row) for row in rows]

    def insert_mood_entry(
        self,
        user_id: int,
        date: str,
        mood: int,
        note: Optional[str],
        time: Optional[str] = None,
    ) -> MoodEntry:
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT INTO mood_entries"
                " (user_id, date, time, mood, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, date, time, mood, note, _local_now()),
            )
            row = conn.execute(
                "SELECT id, date, time, mood, note, created_at"
                " FROM mood_entries WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("mood insert produced no row")
        return _mood_from_row(row)

    def delete_mood_entry(self, user_id: int, entry_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM mood_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            return cursor.rowcount > 0

    # ---- habit entries (r1-quests-xp S3a) ----

    def list_habit_entries(self, user_id: int) -> list[HabitEntry]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, time, habit_type, created_at"
                " FROM habit_entries WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
        return [_habit_from_row(row) for row in rows]

    def insert_habit_entry(
        self,
        user_id: int,
        date: str,
        habit_type: str,
        time: Optional[str] = None,
    ) -> HabitEntry:
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT INTO habit_entries"
                " (user_id, date, time, habit_type, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (user_id, date, time, habit_type, _local_now()),
            )
            row = conn.execute(
                "SELECT id, date, time, habit_type, created_at"
                " FROM habit_entries WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("habit insert produced no row")
        return _habit_from_row(row)

    def delete_habit_entry(self, user_id: int, entry_id: int) -> bool:
        # Ownership check inside the DELETE: a cross-user id deletes nothing.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM habit_entries WHERE id = ? AND user_id = ?",
                (entry_id, user_id),
            )
            return cursor.rowcount > 0

    # ---- planned rest days (R3) ----

    def list_rest_days(self, user_id: int) -> set[str]:
        """Every date the user marked as a rest day, past and planned."""
        with self._tx() as conn:
            return _rest_days(conn, user_id)

    def add_rest_day(self, user_id: int, day: date) -> bool:
        """Mark a rest day; False when it would pass the limit. The check and
        the insert share one transaction. Marking a day twice changes
        nothing."""
        with self._tx() as conn:
            if not rest.within_limit(day, _rest_days(conn, user_id)):
                return False
            conn.execute(
                "INSERT OR IGNORE INTO rest_days (user_id, date) VALUES (?, ?)",
                (user_id, day.isoformat()),
            )
        return True

    def delete_rest_day(self, user_id: int, day: date) -> bool:
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM rest_days WHERE user_id = ? AND date = ?",
                (user_id, day.isoformat()),
            )
            return cursor.rowcount > 0

    # ---- quiet days (R6) ----

    def list_days_off(self, user_id: int) -> set[str]:
        """The planned rest days and the quiet days: none is a missed day."""
        with self._tx() as conn:
            return _days_off(conn, user_id)

    def is_quiet_day(self, user_id: int, day: date) -> bool:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT 1 FROM quiet_days WHERE user_id = ? AND date = ?",
                (user_id, day.isoformat()),
            ).fetchone()
        return row is not None

    def start_quiet_day(
        self, user_id: int, day: date, swaps: Sequence[tuple[int, Quest]]
    ) -> None:
        """Mark the day and swap its quests in one transaction. A second start
        changes nothing."""
        with self._tx() as conn:
            marked = conn.execute(
                "INSERT OR IGNORE INTO quiet_days (user_id, date) VALUES (?, ?)",
                (user_id, day.isoformat()),
            )
            if marked.rowcount:
                _swap_quests(conn, user_id, swaps, QUIET_SOURCE)

    def end_quiet_day(self, user_id: int, day: date) -> bool:
        """Remove the mark and the open quests that came with it. The same
        number of the quests that left comes back, so the day keeps its size.
        False when the day was not quiet."""
        owned = (user_id, day.isoformat(), QUIET_SOURCE)
        with self._tx() as conn:
            unmarked = conn.execute(
                "DELETE FROM quiet_days WHERE user_id = ? AND date = ?", owned[:2]
            )
            if not unmarked.rowcount:
                return False
            removed = conn.execute(
                "DELETE FROM quests WHERE user_id = ? AND date = ? AND source = ?"
                " AND status = 'open'",
                owned,
            )
            conn.execute(
                "UPDATE quests SET status = 'open', source = 'rules' WHERE id IN"
                " (SELECT id FROM quests WHERE user_id = ? AND date = ? AND source = ?"
                " AND status = 'replaced' ORDER BY id LIMIT ?)",
                (*owned, removed.rowcount),
            )
        return True

    def swap_quests(
        self, user_id: int, swaps: Sequence[tuple[int, Quest]], source: str
    ) -> None:
        """Replace open quests without using the one replacement of the day."""
        with self._tx() as conn:
            _swap_quests(conn, user_id, swaps, source)

    def replace_quest(
        self, user_id: int, quest_id: int, draft: Quest, source: str
    ) -> Optional[Quest]:
        """Use the one replacement of the day: replace an open quest with
        ``draft`` and return the new row. None when, at this moment, the quest is
        not open, the replacement is used or the key is already in the day."""
        with self._tx() as conn:
            taken = conn.execute(
                "SELECT 1 FROM quests WHERE user_id = ? AND date = ? AND quest_key = ?",
                (user_id, draft.date, draft.quest_key),
            ).fetchone()
            if taken or _count_replaced(conn, user_id, draft.date):
                return None
            _swap_quests(conn, user_id, [(quest_id, draft)], source)
            row = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND date = ? AND quest_key = ?",
                (user_id, draft.date, draft.quest_key),
            ).fetchone()
        return _quest_from_row(row) if row else None

    # ---- active reward checkpoints ----

    REWARD_AFFECTING_KEYS: tuple[str, ...] = (
        "target_weight",
        "start_weight_override",
        "target_bmi",  # moves the resolved target in BMI mode
        "height_cm",  # moves the BMI-derived target in BMI mode
    )

    def reconcile_active_rewards(self) -> None:
        """Reconcile the persisted checkpoint set for every registered user in
        its own transaction (startup entry point after the schema is created)."""
        with self._tx() as conn:
            rows = conn.execute("SELECT id FROM users ORDER BY id").fetchall()
            for row in rows:
                self._reconcile_active_rewards(conn, int(row["id"]))

    def list_active_rewards(self, user_id: int) -> list[dict[str, Any]]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT checkpoint_percent, threshold_kg, earned_at"
                " FROM active_rewards WHERE user_id = ? ORDER BY checkpoint_percent",
                (user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _reconcile_active_rewards(
        self, conn: sqlite3.Connection, user_id: int
    ) -> None:
        """Transactional core: sync one user's active_rewards to the derived
        checkpoint state using the caller's open transaction. Earned
        timestamps survive while a checkpoint stays active; revoked rows are
        removed and re-earned ones get a fresh local timestamp."""
        entry_rows = conn.execute(
            "SELECT id, date, time, weight_kg, created_at FROM weight_entries"
            " WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        entries = [_weight_from_row(row) for row in entry_rows]
        state = reward_state(entries, self._settings_from_conn(user_id, conn))
        existing = {
            row["checkpoint_percent"]
            for row in conn.execute(
                "SELECT checkpoint_percent FROM active_rewards WHERE user_id = ?",
                (user_id,),
            ).fetchall()
        }
        derived = {cp.percent for cp in state.active}
        for percent in existing - derived:
            conn.execute(
                "DELETE FROM active_rewards WHERE user_id = ? AND checkpoint_percent = ?",
                (user_id, percent),
            )
        for cp in state.active:
            conn.execute(
                "INSERT INTO active_rewards"
                " (user_id, checkpoint_percent, threshold_kg, earned_at)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(user_id, checkpoint_percent) DO UPDATE SET"
                " threshold_kg = excluded.threshold_kg",
                (user_id, cp.percent, cp.threshold_kg, _local_now()),
            )

    # ---- identity: users ----

    def create_user(
        self,
        username: str,
        password_hash: str,
        salt: str,
        email: Optional[str] = None,
    ) -> User:
        """Insert a user; raise DuplicateUsernameError on a taken username and
        DuplicateEmailError on an email already owned by another account.

        Every account starts with an empty dataset; legacy pre-auth rows were
        discarded during migration, so there is no backfill to claim.
        """
        with self._tx() as conn:
            if email is not None and self._email_taken(conn, email):
                raise DuplicateEmailError(email)
            try:
                cursor = conn.execute(
                    "INSERT INTO users (username, password_hash, salt, created_at, email)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (username, password_hash, salt, _utc_now(), email),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateUsernameError(username) from exc
            lastrowid = cursor.lastrowid
            if lastrowid is None:
                raise RuntimeError("user insert produced no row id")
            user_id = int(lastrowid)
            row = conn.execute(
                "SELECT id, username, password_hash, salt, created_at, email"
                " FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            raise RuntimeError("user insert produced no row")
        return _user_from_row(row)

    @staticmethod
    def _email_taken(conn: sqlite3.Connection, email: str) -> bool:
        """Whether any user row already owns this email (partial-index check)."""
        row = conn.execute(
            "SELECT 1 FROM users WHERE email = ? LIMIT 1", (email,)
        ).fetchone()
        return row is not None

    def get_user_by_username(self, username: str) -> Optional[User]:
        """Fetch a user by its stored (lowercased) username."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, salt, created_at, email"
                " FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        return _user_from_row(row) if row is not None else None

    def get_user_by_email(self, email: str) -> Optional[User]:
        """Fetch the user owning this (normalized, lowercased) email. The
        partial UNIQUE index guarantees at most one owner."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, salt, created_at, email"
                " FROM users WHERE email = ?",
                (email,),
            ).fetchone()
        return _user_from_row(row) if row is not None else None

    def set_user_email(self, user_id: int, email: str) -> User:
        """Set (or replace) a user's email; raises DuplicateEmailError when the
        address is already owned by a different account. Returns the updated
        user."""
        with self._tx() as conn:
            taken = conn.execute(
                "SELECT 1 FROM users WHERE email = ? AND id != ? LIMIT 1",
                (email, user_id),
            ).fetchone()
            if taken is not None:
                raise DuplicateEmailError(email)
            conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))
            row = conn.execute(
                "SELECT id, username, password_hash, salt, created_at, email"
                " FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            raise RuntimeError("user update produced no row")
        return _user_from_row(row)

    def list_users(self) -> list[User]:
        """All users in registration order — the scheduler's iteration source."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, username, password_hash, salt, created_at, email"
                " FROM users ORDER BY id"
            ).fetchall()
        return [_user_from_row(row) for row in rows]

    def delete_user(self, user_id: int) -> None:
        """Delete a user and every row they own, in one transaction. The tables
        come from the schema, so a new table with a ``user_id`` is included.
        Rows that point at the user from the other side of a friendship go with
        the users row (ON DELETE CASCADE)."""
        with self._tx() as conn:
            tables = conn.execute(
                "SELECT m.name FROM sqlite_master m JOIN pragma_table_info(m.name) c"
                " WHERE m.type = 'table' AND c.name = 'user_id'"
            ).fetchall()
            for table in tables:
                conn.execute(
                    f"DELETE FROM {table['name']} WHERE user_id = ?", (user_id,)
                )
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    # ---- identity: sessions ----

    def create_session(
        self, user_id: int, token_hash: str, expires_at: str
    ) -> Session:
        """Insert a session row, opportunistically sweeping expired ones first."""
        with self._tx() as conn:
            conn.execute(
                "DELETE FROM sessions WHERE expires_at <= ?", (_utc_now(),)
            )
            cursor = conn.execute(
                "INSERT INTO sessions (user_id, token_hash, created_at, expires_at)"
                " VALUES (?, ?, ?, ?)",
                (user_id, token_hash, _utc_now(), expires_at),
            )
            row = conn.execute(
                "SELECT id, user_id, token_hash, created_at, expires_at"
                " FROM sessions WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("session insert produced no row")
        return _session_from_row(row)

    def get_user_by_session(self, token_hash: str) -> Optional[User]:
        """Resolve a session token hash to its user, excluding expired rows."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT u.id, u.username, u.password_hash, u.salt, u.created_at, u.email"
                " FROM sessions s JOIN users u ON u.id = s.user_id"
                " WHERE s.token_hash = ? AND s.expires_at > ?",
                (token_hash, _utc_now()),
            ).fetchone()
        return _user_from_row(row) if row is not None else None

    def delete_session(self, token_hash: str) -> bool:
        """Revoke one session; return whether a row was removed."""
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
            )
            return cursor.rowcount > 0

    def delete_sessions_for_user(self, user_id: int) -> int:
        """Revoke every session for a user (password reset, log out everywhere);
        return the number of rows removed."""
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM sessions WHERE user_id = ?", (user_id,)
            )
            return cursor.rowcount

    def delete_expired_sessions(self, now: str) -> int:
        """Sweep sessions expired by the given UTC cutoff; return the count."""
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM sessions WHERE expires_at <= ?", (now,)
            )
            return cursor.rowcount

    # ---- identity: password-reset tokens -------

    def create_reset_token(
        self, user_id: int, token_hash: str, expires_at: str
    ) -> ResetToken:
        """Insert a one-time reset token, opportunistically sweeping expired
        ones first (same pattern as create_session)."""
        with self._tx() as conn:
            conn.execute(
                "DELETE FROM reset_tokens WHERE expires_at <= ?", (_utc_now(),)
            )
            cursor = conn.execute(
                "INSERT INTO reset_tokens (user_id, token_hash, created_at, expires_at)"
                " VALUES (?, ?, ?, ?)",
                (user_id, token_hash, _utc_now(), expires_at),
            )
            row = conn.execute(
                "SELECT id, user_id, token_hash, created_at, expires_at"
                " FROM reset_tokens WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        if row is None:
            raise RuntimeError("reset token insert produced no row")
        return _reset_token_from_row(row)

    def get_user_by_reset_token(self, token_hash: str) -> Optional[User]:
        """Resolve a one-time reset token hash to its user, excluding expired
        rows. Missing and expired tokens both resolve to None so the route
        treats them identically."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT u.id, u.username, u.password_hash, u.salt, u.created_at, u.email"
                " FROM reset_tokens t JOIN users u ON u.id = t.user_id"
                " WHERE t.token_hash = ? AND t.expires_at > ?",
                (token_hash, _utc_now()),
            ).fetchone()
        return _user_from_row(row) if row is not None else None

    def delete_reset_token(self, token_hash: str) -> bool:
        """Consume a one-time reset token; return whether a row was removed."""
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM reset_tokens WHERE token_hash = ?", (token_hash,)
            )
            return cursor.rowcount > 0

    def reset_user_password(
        self,
        user_id: int,
        password_hash: str,
        salt: str,
        token_hash: str,
    ) -> None:
        """Atomic password reset: update the scrypt hash/salt, consume the
        one-time token, and revoke every session for the user — all inside
        one transaction, so a crash cannot leave a usable token or live
        sessions behind a rotated password."""
        with self._tx() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
                (password_hash, salt, user_id),
            )
            conn.execute(
                "DELETE FROM reset_tokens WHERE token_hash = ?", (token_hash,)
            )
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    def change_user_password(
        self, user_id: int, password_hash: str, salt: str, keep_session: str
    ) -> None:
        """Atomic password change: update the scrypt hash/salt, drop every open
        reset token, and revoke every session except ``keep_session`` (the
        token hash of the device that made the change)."""
        with self._tx() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
                (password_hash, salt, user_id),
            )
            conn.execute("DELETE FROM reset_tokens WHERE user_id = ?", (user_id,))
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                (user_id, keep_session),
            )

    # ---- settings ----

    def get_settings(self, user_id: int) -> AppSettings:
        with self._tx() as conn:
            return self._settings_from_conn(user_id, conn)

    def _settings_from_conn(
        self, user_id: int, conn: sqlite3.Connection
    ) -> AppSettings:
        rows = conn.execute(
            "SELECT key, value FROM settings WHERE user_id = ?", (user_id,)
        ).fetchall()
        stored = {row["key"]: row["value"] for row in rows}
        return AppSettings(
            target_weight=_optional_float(stored.get("target_weight")),
            target_bmi=_optional_float(stored.get("target_bmi")),
            tip_time=str(stored.get("tip_time", DEFAULT_SETTINGS["tip_time"])),
            reminder_time=str(
                stored.get("reminder_time", DEFAULT_SETTINGS["reminder_time"])
            ),
            reminder_weekday=_optional_int(
                stored.get("reminder_weekday", DEFAULT_SETTINGS["reminder_weekday"])
            ),
            exercise_time=str(
                stored.get("exercise_time", DEFAULT_SETTINGS["exercise_time"])
            ),
            summary_push=_optional_bool(
                stored.get("summary_push", str(DEFAULT_SETTINGS["summary_push"]))
            ),
            start_weight_override=_optional_float(
                stored.get("start_weight_override")
            ),
            height_cm=_optional_float(stored.get("height_cm")),
            # Plain strings: the settings table is key/value with no schema
            # columns, so defaults cover rows that predate these keys.
            weight_unit=str(
                stored.get("weight_unit", DEFAULT_SETTINGS["weight_unit"])
            ),
            height_unit=str(
                stored.get("height_unit", DEFAULT_SETTINGS["height_unit"])
            ),
            target_unit=str(
                stored.get("target_unit", DEFAULT_SETTINGS["target_unit"])
            ),
            weight_display=str(
                stored.get("weight_display", DEFAULT_SETTINGS["weight_display"])
            ),
            theme=str(stored.get("theme", DEFAULT_SETTINGS["theme"])),
            accent=str(stored.get("accent", DEFAULT_SETTINGS["accent"])),
            onboarding_complete=_optional_bool(stored.get("onboarding_complete")),
            # Goals & lifestyle (user-onboarding): nullable strings default to
            # None; JSON lists default to [] and round-trip with order intact.
            primary_goal=_optional_str(stored.get("primary_goal")),
            secondary_goals=_optional_json_list(stored.get("secondary_goals")),
            health_domains=_optional_json_list(stored.get("health_domains")),
            activity_level=_optional_str(stored.get("activity_level")),
            sky_town=_optional_str(stored.get("sky_town")),
            sky_lat=_optional_float(stored.get("sky_lat")),
            sky_lon=_optional_float(stored.get("sky_lon")),
        )

    def _apply_settings(
        self, conn: sqlite3.Connection, user_id: int, updates: dict[str, Any]
    ) -> None:
        """Persist one settings update batch using the caller's transaction.
        None deletes the row (restore default); anything else upserts the
        string form. Shared by update_settings and complete_onboarding."""
        for key, value in updates.items():
            if value is None:
                conn.execute(
                    "DELETE FROM settings WHERE user_id = ? AND key = ?",
                    (user_id, key),
                )
            else:
                conn.execute(
                    "INSERT INTO settings (user_id, key, value) VALUES (?, ?, ?)"
                    " ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
                    (user_id, key, _settings_value(value)),
                )

    def update_settings(self, user_id: int, updates: dict[str, Any]) -> None:
        with self._tx() as conn:
            self._apply_settings(conn, user_id, updates)
            if any(key in self.REWARD_AFFECTING_KEYS for key in updates):
                self._reconcile_active_rewards(conn, user_id)

    def complete_onboarding(
        self, user_id: int, payload: dict[str, Any]
    ) -> None:
        """Atomic wizard completion: settings, today's first weight entry, and
        reward reconciliation in one transaction.

        ``payload`` is the validated OnboardingIn dump: height, one target,
        unit/schedule preferences, and the first weight. The flag is written
        inside the same transaction as everything else, so a mid-transaction
        failure leaves no settings, weight, or reward change behind, and a
        re-POST (same or updated prefs) overwrites rather than appends.
        """
        with self._tx() as conn:
            updates: dict[str, Any] = dict(payload)
            updates.pop("weight_kg", None)
            updates["onboarding_complete"] = "True"
            # AD2: exactly one of target_weight/target_bmi is present (the
            # OnboardingIn XOR); null the other so a mode switch on a later
            # POST cannot leave two persisted targets (same rule as put_settings).
            if updates.get("target_weight") is not None:
                updates["target_bmi"] = None
            elif updates.get("target_bmi") is not None:
                updates["target_weight"] = None
            self._apply_settings(conn, user_id, updates)
            self._upsert_entry_conn(
                conn, user_id, _today(), float(payload["weight_kg"]), None
            )
            self._reconcile_active_rewards(conn, user_id)

    # ---- push subscriptions ----

    def add_subscription(
        self, user_id: int, endpoint: str, p256dh: str, auth: str
    ) -> PushSubscription:
        # endpoint stays globally UNIQUE (one browser = one subscription); a
        # re-subscribe from another user reassigns ownership to the caller.
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(endpoint) DO UPDATE SET"
                " user_id = excluded.user_id, p256dh = excluded.p256dh,"
                " auth = excluded.auth",
                (user_id, endpoint, p256dh, auth),
            )
            row = conn.execute(
                "SELECT id, endpoint, p256dh, auth, created_at"
                " FROM push_subscriptions WHERE endpoint = ?",
                (endpoint,),
            ).fetchone()
        if row is None:
            raise RuntimeError("subscription insert produced no row")
        return _subscription_from_row(row)

    def list_subscriptions(self, user_id: int) -> list[PushSubscription]:
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, endpoint, p256dh, auth, created_at"
                " FROM push_subscriptions WHERE user_id = ? ORDER BY id",
                (user_id,),
            ).fetchall()
        return [_subscription_from_row(row) for row in rows]

    def remove_subscription(self, user_id: int, endpoint: str) -> bool:
        # Ownership check: a user can only remove their own subscription.
        with self._tx() as conn:
            cursor = conn.execute(
                "DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?",
                (endpoint, user_id),
            )
            return cursor.rowcount > 0

    # ---- notifications sent (scheduler dedupe) ----

    def is_notification_sent(self, user_id: int, date: str, notif_type: str) -> bool:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT 1 FROM notifications_sent"
                " WHERE user_id = ? AND date = ? AND type = ?",
                (user_id, date, notif_type),
            ).fetchone()
        return row is not None

    def mark_notification_sent(
        self,
        user_id: int,
        date: str,
        notif_type: str,
        sent_at: Optional[str] = None,
    ) -> None:
        # The scheduler passes its own tick's local wall time so persisted
        # sent_at matches the event; direct callers default to a fresh local now.
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO notifications_sent"
                " (user_id, date, type, sent_at) VALUES (?, ?, ?, ?)",
                (user_id, date, notif_type, sent_at or _local_now()),
            )


    # ---- friends (R10) ----

    def set_friend_code(self, user_id: int, code_hash: str, expires_at: str) -> None:
        """Store a new code; the user's previous code stops working."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO friend_codes (user_id, code_hash, expires_at)"
                " VALUES (?, ?, ?)"
                " ON CONFLICT(user_id) DO UPDATE SET"
                " code_hash = excluded.code_hash, expires_at = excluded.expires_at",
                (user_id, code_hash, expires_at),
            )

    def delete_friend_code(self, user_id: int) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM friend_codes WHERE user_id = ?", (user_id,))

    def get_friend_code_owner(self, code_hash: str) -> Optional[User]:
        """The user who made a code that still works, or None."""
        with self._tx() as conn:
            return _code_owner(conn, code_hash)

    def add_friend(
        self, user_id: int, code_hash: str, day: date
    ) -> Literal["added", "unknown", "own", "already", "full"]:
        """Connect ``user_id`` with the owner of the code, and use up the code.
        Any other result changes nothing."""
        with self._tx() as conn:
            owner = _code_owner(conn, code_hash)
            if owner is None:
                return "unknown"
            if owner.id == user_id:
                return "own"
            if _are_friends(conn, user_id, owner.id):
                return "already"
            for person in (user_id, owner.id):
                count = conn.execute(
                    "SELECT COUNT(*) FROM friends WHERE user_id = ?", (person,)
                ).fetchone()[0]
                if count >= FRIENDS_MAX:
                    return "full"
            conn.executemany(
                "INSERT INTO friends (user_id, friend_id, since) VALUES (?, ?, ?)",
                [
                    (user_id, owner.id, day.isoformat()),
                    (owner.id, user_id, day.isoformat()),
                ],
            )
            conn.execute("DELETE FROM friend_codes WHERE user_id = ?", (owner.id,))
        return "added"

    def list_friends(self, user_id: int, day: date) -> list[FriendLink]:
        """The friends of one user by name, with both sides' choices and the
        cheers of ``day``."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT mine.friend_id, users.username, mine.since,"
                " mine.share_activity, mine.paused, mine.cheer_push,"
                " theirs.share_activity AS friend_shares_activity,"
                " theirs.paused AS friend_paused,"
                " received.cheer_key AS cheer, sent.cheer_key AS sent"
                " FROM friends mine"
                " JOIN friends theirs ON theirs.user_id = mine.friend_id"
                " AND theirs.friend_id = mine.user_id"
                " JOIN users ON users.id = mine.friend_id"
                " LEFT JOIN cheers received ON received.user_id = mine.friend_id"
                " AND received.friend_id = mine.user_id AND received.date = ?"
                " LEFT JOIN cheers sent ON sent.user_id = mine.user_id"
                " AND sent.friend_id = mine.friend_id AND sent.date = ?"
                " WHERE mine.user_id = ? ORDER BY users.username",
                (day.isoformat(), day.isoformat(), user_id),
            ).fetchall()
        return [
            FriendLink(
                friend_id=row["friend_id"],
                username=row["username"],
                since=row["since"],
                mine=FriendChoices(
                    share_activity=bool(row["share_activity"]),
                    paused=bool(row["paused"]),
                    cheer_push=bool(row["cheer_push"]),
                ),
                friend_shares_activity=bool(row["friend_shares_activity"]),
                friend_paused=bool(row["friend_paused"]),
                cheer=row["cheer"],
                cheered=row["sent"] is not None,
            )
            for row in rows
        ]

    def update_friend_choices(
        self,
        user_id: int,
        friend_id: int,
        share_activity: Optional[bool] = None,
        paused: Optional[bool] = None,
        cheer_push: Optional[bool] = None,
    ) -> bool:
        """Change the user's own choices about a friend; None keeps a choice.
        A pause takes away the shared meals between the two. Their rows stay as
        answered, because a second send must not show the sender that they went.
        Returns whether the two are friends."""
        with self._tx() as conn:
            if paused:
                conn.execute(
                    "UPDATE meal_shares SET answered = 1"
                    " WHERE (user_id = ? AND friend_id = ?)"
                    " OR (user_id = ? AND friend_id = ?)",
                    (user_id, friend_id, friend_id, user_id),
                )
            cursor = conn.execute(
                "UPDATE friends SET share_activity = COALESCE(?, share_activity),"
                " paused = COALESCE(?, paused), cheer_push = COALESCE(?, cheer_push)"
                " WHERE user_id = ? AND friend_id = ?",
                (share_activity, paused, cheer_push, user_id, friend_id),
            )
            return cursor.rowcount > 0

    def remove_friend(self, user_id: int, friend_id: int) -> bool:
        """End a friendship for both sides and delete the cheers and the shared
        meals between them.
        The user's open code stops too: the removed friend may have it, and must
        not connect again without a new one."""
        with self._tx() as conn:
            conn.execute("DELETE FROM friend_codes WHERE user_id = ?", (user_id,))
            for table in ("cheers", "meal_shares"):
                _delete_between(conn, table, user_id, friend_id)
            return _delete_between(conn, "friends", user_id, friend_id) > 0

    def add_cheer(
        self, user_id: int, friend_id: int, cheer_key: str, day: date
    ) -> Literal["muted", "push", "already", "unknown"]:
        """Store the one cheer of ``day`` from a user to a friend. "push" and
        "muted" both store it; "muted" means that the friend wants no
        notification."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT cheer_push FROM friends WHERE user_id = ? AND friend_id = ?",
                (friend_id, user_id),
            ).fetchone()
            if row is None:
                return "unknown"
            cursor = conn.execute(
                "INSERT INTO cheers (user_id, friend_id, cheer_key, date)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(user_id, friend_id) DO UPDATE SET"
                " cheer_key = excluded.cheer_key, date = excluded.date"
                " WHERE cheers.date != excluded.date",
                (user_id, friend_id, cheer_key, day.isoformat()),
            )
            if cursor.rowcount == 0:
                return "already"
        return "push" if row["cheer_push"] else "muted"

    def add_meal_share(
        self, user_id: int, friend_id: int, meal_id: int, portions: float, day: date
    ) -> Literal["muted", "push", "unknown", "paused", "meal", "old", "already", "full"]:
        """Copy the user's meal for a friend, with the calories of one portion.
        "push" and "muted" are a good send. If the friend paused, the friend does
        not get the meal, and the answer is "muted", because the app does not tell
        the user about the pause."""
        with self._tx() as conn:
            _delete_old_shares(conn, day)
            choices = conn.execute(
                "SELECT mine.paused, theirs.paused AS friend_paused, theirs.cheer_push"
                " FROM friends mine JOIN friends theirs"
                " ON theirs.user_id = mine.friend_id AND theirs.friend_id = mine.user_id"
                " WHERE mine.user_id = ? AND mine.friend_id = ?",
                (user_id, friend_id),
            ).fetchone()
            if choices is None:
                return "unknown"
            if choices["paused"]:
                return "paused"
            meal = conn.execute(
                "SELECT date, time, calories, description FROM meal_entries"
                " WHERE id = ? AND user_id = ?",
                (meal_id, user_id),
            ).fetchone()
            if meal is None:
                return "meal"
            if meal["date"] not in (
                day.isoformat(),
                (day - timedelta(days=1)).isoformat(),
            ):
                return "old"
            if conn.execute(
                "SELECT 1 FROM meal_shares WHERE meal_id = ? AND friend_id = ?",
                (meal_id, friend_id),
            ).fetchone():
                return "already"
            sent = conn.execute(
                "SELECT COUNT(*) FROM meal_shares"
                " WHERE user_id = ? AND friend_id = ? AND sent_on = ?",
                (user_id, friend_id, day.isoformat()),
            ).fetchone()[0]
            if sent >= MEAL_SHARES_PER_DAY:
                return "full"
            conn.execute(
                "INSERT INTO meal_shares (user_id, friend_id, meal_id, name,"
                " calories, date, time, sent_on, answered)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    user_id,
                    friend_id,
                    meal_id,
                    (meal["description"] or "")[:SAVED_MEAL_NAME_MAX].strip(),
                    max(1, round(meal["calories"] / portions)),
                    meal["date"],
                    meal["time"],
                    day.isoformat(),
                    choices["friend_paused"],
                ),
            )
        if choices["friend_paused"] or not choices["cheer_push"]:
            return "muted"
        return "push"

    def list_meal_shares(self, user_id: int, day: date) -> list[SharedMeal]:
        """The meals that friends sent to the user and that wait for an answer."""
        with self._tx() as conn:
            _delete_old_shares(conn, day)
            rows = conn.execute(
                "SELECT s.id, users.username, s.name, s.calories, s.date, s.time"
                " FROM meal_shares s JOIN users ON users.id = s.user_id"
                " WHERE s.friend_id = ? AND s.answered = 0 AND s.meal_id IS NOT NULL"
                " ORDER BY s.id",
                (user_id,),
            ).fetchall()
        return [SharedMeal(**dict(row)) for row in rows]

    def answer_meal_share(self, user_id: int, share_id: int) -> bool:
        """Take a meal off the list of the user who got it. The sender cannot see
        this. Returns whether the meal was on the list."""
        with self._tx() as conn:
            cursor = conn.execute(
                "UPDATE meal_shares SET answered = 1"
                " WHERE id = ? AND friend_id = ? AND answered = 0",
                (share_id, user_id),
            )
            return cursor.rowcount > 0

    # ---- health import (R4) ----

    def set_import_key(self, user_id: int, key_hash: str) -> None:
        """Store a new key; the user's previous key stops working."""
        with self._tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO import_keys (user_id, key_hash, created_at)"
                " VALUES (?, ?, ?)",
                (user_id, key_hash, _local_now()),
            )

    def get_import_key(self, user_id: int) -> Optional[ImportKey]:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT created_at, last_used_at FROM import_keys WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return ImportKey(
            created_at=row["created_at"], last_used_at=row["last_used_at"]
        )

    def delete_import_key(self, user_id: int) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM import_keys WHERE user_id = ?", (user_id,))

    def get_user_by_import_key(self, key_hash: str) -> Optional[User]:
        """The owner of a key, or None. Records the time of use."""
        with self._tx() as conn:
            conn.execute(
                "UPDATE import_keys SET last_used_at = ? WHERE key_hash = ?",
                (_local_now(), key_hash),
            )
            row = conn.execute(
                "SELECT users.* FROM import_keys"
                " JOIN users ON users.id = import_keys.user_id"
                " WHERE import_keys.key_hash = ?",
                (key_hash,),
            ).fetchone()
        return _user_from_row(row) if row is not None else None

    def import_health(self, user_id: int, key_hash: str, batch: HealthImport) -> bool:
        """Store one payload in one transaction. The same payload again
        changes nothing. Deletions run first: a phone app may delete a record
        and write it again under a new id in the same payload. Returns False,
        and stores nothing, when the key stopped during the upload."""
        with self._tx() as conn:
            if not conn.execute(
                "SELECT 1 FROM import_keys WHERE user_id = ? AND key_hash = ?",
                (user_id, key_hash),
            ).fetchone():
                return False
            for kind, record_id in batch.deleted:
                _delete_imported(conn, user_id, kind, record_id)
            for sample in batch.samples:
                _store_sample(conn, user_id, sample)
            for workout in batch.workouts:
                _store_workout(conn, user_id, workout)
        return True

    def list_health_days(self, user_id: int, kind: str, since: str) -> list[DayTotal]:
        """The total of one kind per date from ``since`` on, oldest first."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT date, SUM(value) AS total FROM health_samples"
                " WHERE user_id = ? AND kind = ? AND date >= ?"
                " GROUP BY date ORDER BY date",
                (user_id, kind, since),
            ).fetchall()
        return [DayTotal(date=row["date"], value=int(row["total"])) for row in rows]

    def tracks_steps(self, user_id: int, today: date) -> bool:
        """Whether the user's phone sent steps recently (the walk quest)."""
        since = today - timedelta(days=WALK_QUEST_ACTIVE_DAYS)
        return bool(self.list_health_days(user_id, "steps", since.isoformat()))

    # ---- daily quests (r1-quests-xp) ----

    def insert_quests(
        self, user_id: int, date_str: str, drafts: Sequence[Quest]
    ) -> list[Quest]:
        """Persist any of ``drafts`` not already assigned to the user+date
        (idempotent — regenerating the same day adds nothing) and return every
        row for the day in insertion order. Replacement passes the single
        eligible draft; already-assigned keys are skipped."""
        with self._tx() as conn:
            existing = {
                row["quest_key"]
                for row in conn.execute(
                    "SELECT quest_key FROM quests WHERE user_id = ? AND date = ?",
                    (user_id, date_str),
                ).fetchall()
            }
            for draft in drafts:
                if draft.quest_key in existing:
                    continue
                _insert_quest(conn, user_id, date_str, draft)
                existing.add(draft.quest_key)
            rows = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND date = ? ORDER BY id",
                (user_id, date_str),
            ).fetchall()
        return [_quest_from_row(row) for row in rows]

    def list_quests_for_date(self, user_id: int, date_str: str) -> list[Quest]:
        """All quest rows for one user+date, oldest first (insertion order)."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND date = ? ORDER BY id",
                (user_id, date_str),
            ).fetchall()
        return [_quest_from_row(row) for row in rows]

    def get_quest(self, user_id: int, quest_id: int) -> Optional[Quest]:
        """Ownership-scoped single-row read; None for a foreign/missing id (404
        at the API — the same concealment as update_quest_status)."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE id = ? AND user_id = ?",
                (quest_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return _quest_from_row(row)

    def list_quest_history(
        self, user_id: int, before_date: str, limit: int = 10
    ) -> list[Quest]:
        """Newest quest rows strictly before ``before_date`` (past days' history),
        newest date first, capped at ``limit`` — the bounded history the GET
        endpoint returns alongside today's current rows."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND date < ?"
                " ORDER BY date DESC, id DESC LIMIT ?",
                (user_id, before_date, limit),
            ).fetchall()
        return [_quest_from_row(row) for row in rows]

    def list_quests_between(
        self, user_id: int, from_date: str, before_date: str
    ) -> list[Quest]:
        """Every quest row with from_date <= date < before_date, newest date
        first — the history the quest score reads (recommend.py)."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND date >= ? AND date < ?"
                " ORDER BY date DESC, id DESC",
                (user_id, from_date, before_date),
            ).fetchall()
        return [_quest_from_row(row) for row in rows]

    def last_active_date(self, user_id: int, before: date) -> Optional[date]:
        """The newest date before ``before`` with a log row or a done quest, or
        None. A quest completed by hand counts, as it does for momentum."""
        with self._tx() as conn:
            quest_rows, log_rows = _momentum_day_rows(
                conn, user_id, date.min.isoformat(), (before - timedelta(days=1)).isoformat()
            )
        days = [row["date"] for row in log_rows]
        days += [row["date"] for row in quest_rows if row["done_n"]]
        return date.fromisoformat(max(days)) if days else None

    def update_quest_status(
        self,
        user_id: int,
        quest_id: int,
        status: str,
        source: str = "manual",
    ) -> Optional[Quest]:
        """Ownership-scoped status write; returns the updated quest, or None
        for a foreign/missing id (404 at the API). completed_at is stamped
        with the local wall clock when the quest becomes done and cleared
        otherwise. Transition rules live in quests.py — this method persists a
        decided transition."""
        completed_at = _local_now() if status == "done" else None
        with self._tx() as conn:
            conn.execute(
                "UPDATE quests SET status = ?, source = ?, completed_at = ?"
                " WHERE id = ? AND user_id = ?",
                (status, source, completed_at, quest_id, user_id),
            )
            row = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE id = ? AND user_id = ?",
                (quest_id, user_id),
            ).fetchone()
        if row is None:
            return None
        return _quest_from_row(row)

    def complete_detected_quest(self, user_id: int, quest_id: int) -> bool:
        """Mark a quest done from log data, only while it is still open: the
        user may skip or replace it at the same moment."""
        with self._tx() as conn:
            cursor = conn.execute(
                "UPDATE quests SET status = 'done', source = 'detected',"
                " completed_at = ? WHERE id = ? AND user_id = ? AND status = 'open'",
                (_local_now(), quest_id, user_id),
            )
        return cursor.rowcount > 0

    def set_quest_level(
        self, user_id: int, quest_id: int, draft: Quest
    ) -> Optional[Quest]:
        """Give an open quest the text, XP and difficulty of ``draft``. The
        status check is in the UPDATE, so a quest that completes at the same
        time keeps its XP. None when no open quest matches."""
        with self._tx() as conn:
            updated = conn.execute(
                "UPDATE quests SET title = ?, description = ?, xp_value = ?,"
                " difficulty = ?, source = ?"
                " WHERE id = ? AND user_id = ? AND status = 'open'",
                (
                    draft.title,
                    draft.description,
                    draft.xp_value,
                    draft.difficulty,
                    CHOSEN_SOURCE,
                    quest_id,
                    user_id,
                ),
            )
            if updated.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE id = ? AND user_id = ?",
                (quest_id, user_id),
            ).fetchone()
        return _quest_from_row(row)

    def list_assigned_keys_today(self, user_id: int, date_str: str) -> set[str]:
        """Distinct quest keys with any row for the user+date (assigned or
        replaced) — the replacement-exclusion set."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT DISTINCT quest_key FROM quests"
                " WHERE user_id = ? AND date = ?",
                (user_id, date_str),
            ).fetchall()
        return {row["quest_key"] for row in rows}

    def count_replaced_today(self, user_id: int, date_str: str) -> int:
        """Rows of the user+date that the user replaced; the one-per-day cap
        checks this before allowing another replace. A swap by the app (light
        or quiet day) does not count."""
        with self._tx() as conn:
            return _count_replaced(conn, user_id, date_str)

    def quest_detection_facts(self, user_id: int, date_str: str) -> QuestDetectionFacts:
        """Detection facts for one user+date gathered from the weight,
        exercise, meal, mood, and habit tables. The habit presence is
        HABIT_TYPES-driven: only rows whose habit_type is in the catalogue
        qualify, so a catalogue change propagates here without touching
        quests.py. has_any_entry covers every qualifying row source."""
        habit_placeholders = ",".join("?" for _ in HABIT_TYPES)
        with self._tx() as conn:
            weight = conn.execute(
                "SELECT 1 FROM weight_entries WHERE user_id = ? AND date = ? LIMIT 1",
                (user_id, date_str),
            ).fetchone()
            exercise = conn.execute(
                "SELECT exercise_type, COALESCE(SUM(duration_min), 0) AS total"
                " FROM exercise_entries WHERE user_id = ? AND date = ?"
                " GROUP BY exercise_type",
                (user_id, date_str),
            ).fetchall()
            meal = conn.execute(
                "SELECT 1 FROM meal_entries WHERE user_id = ? AND date = ? LIMIT 1",
                (user_id, date_str),
            ).fetchone()
            mood = conn.execute(
                "SELECT 1 FROM mood_entries WHERE user_id = ? AND date = ? LIMIT 1",
                (user_id, date_str),
            ).fetchone()
            habits = conn.execute(
                f"SELECT DISTINCT habit_type FROM habit_entries"
                f" WHERE user_id = ? AND date = ?"
                f" AND habit_type IN ({habit_placeholders})",
                (user_id, date_str, *HABIT_TYPES),
            ).fetchall()
            steps = conn.execute(
                "SELECT COALESCE(SUM(value), 0) AS total FROM health_samples"
                " WHERE user_id = ? AND kind = 'steps' AND date = ?",
                (user_id, date_str),
            ).fetchone()
        minutes = {row["exercise_type"]: int(row["total"]) for row in exercise}
        return QuestDetectionFacts(
            date=date_str,
            steps=int(steps["total"]),
            habits=frozenset(row["habit_type"] for row in habits),
            exercise_by_type=minutes,
            has_weight=weight is not None,
            exercise_min=sum(minutes.values()),
            has_meal=meal is not None,
            has_mood=mood is not None,
            has_habit=bool(habits),
            has_any_entry=(
                weight is not None
                or bool(exercise)
                or meal is not None
                or mood is not None
                or bool(habits)
            ),
        )

    def total_xp_for_user(self, user_id: int) -> int:
        """Derived XP: the SUM of xp_value across the user's done quests plus
        the SUM of xp_awarded across the user's weekly_awards rows. Open,
        skipped, and replaced quests contribute zero; weekly_awards is the only
        award table (reward_events is dropped on every schema init)."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(xp_value), 0) AS total FROM quests"
                " WHERE user_id = ? AND status = 'done'",
                (user_id,),
            ).fetchone()
            quest_total = int(row["total"])
            row = conn.execute(
                "SELECT COALESCE(SUM(xp_awarded), 0) AS total FROM weekly_awards"
                " WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return quest_total + int(row["total"])

    def list_recent_done_quests(
        self, user_id: int, limit: int = 10
    ) -> list[Quest]:
        """Newest done quests for the user, newest date first, capped at
        ``limit`` — the recent-completions list on GET /api/xp. Quests can
        only be completed on their own date, so date order is completion
        order; id DESC breaks same-day ties."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, date, quest_key, domain, title, description, xp_value,"
                " status, difficulty, source, completed_at, created_at"
                " FROM quests WHERE user_id = ? AND status = 'done'"
                " ORDER BY date DESC, id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [_quest_from_row(row) for row in rows]

    def done_quests_by_domain(self, user_id: int) -> dict[str, DoneQuests]:
        """The finished quests of one user in each domain."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT domain, COUNT(*) AS n, MAX(COALESCE(completed_at, date)) AS last FROM quests"
                " WHERE user_id = ? AND status = 'done' GROUP BY domain",
                (user_id,),
            ).fetchall()
        return {row["domain"]: DoneQuests(int(row["n"]), row["last"]) for row in rows}

    def valley_visits(self, user_id: int) -> dict[str, str]:
        """The animals in the album of one user, with the day of the first visit."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT animal, seen_on FROM valley_visits WHERE user_id = ?", (user_id,)
            ).fetchall()
        return {row["animal"]: row["seen_on"] for row in rows}

    def add_valley_visit(self, user_id: int, animal: str, day: date) -> None:
        """Put an animal in the album. Nothing changes if it is there already, or
        if the day has a new animal: two requests can come at the same time."""
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO valley_visits (user_id, animal, seen_on) VALUES (?, ?, ?)",
                (user_id, animal, day.isoformat()),
            )

    def shop_purchases(self, user_id: int) -> list[ShopPurchase]:
        with self._tx() as conn:
            return _shop_purchases(conn, user_id)

    def buy_item(self, user_id: int, item: ShopItem) -> bool:
        """Pay for a thing and put it in use. The balance check and the purchase
        are one transaction, so two requests cannot pay with the same acorns.
        A thing that the user has already costs nothing more. False if there are
        not enough acorns."""
        with self._tx() as conn:
            purchases = _shop_purchases(conn, user_id)
            if any(bought.item == item.key for bought in purchases):
                return True
            done = conn.execute(
                "SELECT domain, COUNT(*) AS n FROM quests"
                " WHERE user_id = ? AND status = 'done' GROUP BY domain",
                (user_id,),
            ).fetchall()
            if shop.balance({row["domain"]: row["n"] for row in done}, purchases) < item.price:
                return False
            conn.execute(
                "INSERT INTO shop_purchases (user_id, item, price, in_use, bought_at)"
                " VALUES (?, ?, ?, 0, ?)",
                (user_id, item.key, item.price, _local_now()),
            )
            _use_item(conn, user_id, item, True)
        return True

    def use_item(self, user_id: int, item: ShopItem, in_use: bool) -> bool:
        """Put a thing on, or take it off. False if the user does not have it."""
        with self._tx() as conn:
            return _use_item(conn, user_id, item, in_use)

    def momentum_facts(
        self, user_id: int, start: str, end: str
    ) -> list[MomentumDayFacts]:
        """Per-date momentum facts for one user across [start, end] inclusive:
        current assigned quests (replaced rows are not assignments), done
        quests, and log-row counts from the weight/exercise/meal/mood/habit
        tables."""
        with self._tx() as conn:
            quest_rows, log_rows = _momentum_day_rows(conn, user_id, start, end)
        return _merge_momentum_day_facts(quest_rows, log_rows)

    def achievement_facts(self, user_id: int) -> AchievementFacts:
        """One ownership-scoped snapshot for the achievements engine: done
        quest rows (date/quest_key/domain/title), per-date momentum facts across all
        history (same shape as momentum_facts), and per-date summed exercise
        minutes. Every read filters on ``WHERE user_id = ?`` inside one
        transaction, so cross-user rows can never leak into the snapshot."""
        with self._tx() as conn:
            done_rows = conn.execute(
                "SELECT date, quest_key, domain, title FROM quests"
                " WHERE user_id = ? AND status = 'done' ORDER BY date, id",
                (user_id,),
            ).fetchall()
            quest_rows, log_rows = _momentum_day_rows(conn, user_id)
            exercise_rows = conn.execute(
                "SELECT date, SUM(duration_min) AS duration_min"
                " FROM exercise_entries WHERE user_id = ? GROUP BY date",
                (user_id,),
            ).fetchall()
        done_quests = [
            AchievementQuestFact(
                date=row["date"],
                quest_key=row["quest_key"],
                domain=row["domain"],
                title=row["title"],
            )
            for row in done_rows
        ]
        momentum_days = _merge_momentum_day_facts(quest_rows, log_rows)
        exercise_days = [
            ExerciseDayFacts(date=row["date"], duration_min=int(row["duration_min"]))
            for row in exercise_rows
        ]
        return AchievementFacts(
            done_quests=done_quests,
            momentum_days=momentum_days,
            exercise_days=sorted(exercise_days, key=lambda entry: entry.date),
        )

    # ---- weekly objectives (r2-completion · S2) ----

    def weekly_snapshot(self, user_id: int, week: date) -> WeeklySnapshot:
        """One ownership-scoped per-week gather (done quests, Good/Great days,
        already-awarded goals) in a single transaction."""
        with self._tx() as conn:
            return self._weekly_snapshot_conn(conn, user_id, week)

    def _weekly_snapshot_conn(
        self, conn: sqlite3.Connection, user_id: int, week: date
    ) -> WeeklySnapshot:
        """Gather one user's per-week facts using the caller's transaction
        (shared by weekly_state and the reconcile entry points)."""
        start = week.isoformat()
        end = (week + timedelta(days=6)).isoformat()
        done_row = conn.execute(
            "SELECT COUNT(*) AS n FROM quests"
            " WHERE user_id = ? AND status = 'done' AND date BETWEEN ? AND ?",
            (user_id, start, end),
        ).fetchone()
        quest_rows, log_rows = _momentum_day_rows(conn, user_id, start, end)
        awarded_rows = conn.execute(
            "SELECT goal FROM weekly_awards WHERE user_id = ? AND week_start = ?",
            (user_id, start),
        ).fetchall()
        return WeeklySnapshot(
            week=start,
            done_quests=int(done_row["n"]),
            good_days=weekly.good_day_count(_merge_momentum_day_facts(quest_rows, log_rows), week),
            awarded={row["goal"] for row in awarded_rows},
        )

    def _reconcile_weekly_awards(
        self, conn: sqlite3.Connection, user_id: int, snapshot: WeeklySnapshot
    ) -> list[str]:
        """Transactional core: pay the 40-XP award for every met, unpaid goal
        of one week using the caller's open transaction. Returns the goals
        newly paid (met flips); the (user_id, week_start, goal) PK makes a
        repeat call a no-op."""
        flips: list[str] = []
        for goal in weekly.WEEK_GOALS:
            if goal in snapshot.awarded:
                continue
            if weekly.goal_met(goal, weekly.week_count(snapshot, goal)):
                conn.execute(
                    "INSERT INTO weekly_awards"
                    " (user_id, week_start, goal, xp_awarded, awarded_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (user_id, snapshot.week, goal, weekly.WEEK_AWARD_XP, _local_now()),
                )
                flips.append(goal)
        return flips

    def stamp_weekly_activation(
        self, user_id: int, activated_at: Optional[str] = None
    ) -> str:
        """Persist the per-user activation stamp; the first write wins and is
        returned (later reads never move it). Defaults to the local clock."""
        stamp = activated_at or _local_now()
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO weekly_activation (user_id, activated_at)"
                " VALUES (?, ?)",
                (user_id, stamp),
            )
            row = conn.execute(
                "SELECT activated_at FROM weekly_activation WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            raise RuntimeError("weekly activation insert produced no row")
        return row["activated_at"]

    def weekly_state(self, user_id: int, today: Optional[date] = None) -> WeeklyState:
        """One-transaction weekly read: stamps activation when absent, pays
        every due award exactly once, and returns the full response state with
        the goals newly paid by this read (met_flips). History is capped at the
        newest 12 completed weeks, newest first."""
        now = today or date.today()
        current_week = weekly.week_start(now)
        with self._tx() as conn:
            row = conn.execute(
                "SELECT activated_at FROM weekly_activation WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT OR IGNORE INTO weekly_activation"
                    " (user_id, activated_at) VALUES (?, ?)",
                    (user_id, _local_now()),
                )
                row = conn.execute(
                    "SELECT activated_at FROM weekly_activation WHERE user_id = ?",
                    (user_id,),
                ).fetchone()
            if row is None:
                raise RuntimeError("weekly activation write produced no row")
            activation_ts = row["activated_at"]
            activation = date.fromisoformat(activation_ts[:10])
            first = weekly.first_counted_week(activation)
            window_start = min(first, current_week - timedelta(days=7 * 12))
            snapshots: dict[str, WeeklySnapshot] = {}
            met_flips: list[str] = []
            week = window_start
            while week <= current_week:
                snapshot = self._weekly_snapshot_conn(conn, user_id, week)
                snapshots[week.isoformat()] = snapshot
                if week >= first:
                    met_flips.extend(
                        self._reconcile_weekly_awards(conn, user_id, snapshot)
                    )
                week += timedelta(days=7)
        history: list[dict[str, Any]] = []
        week = current_week - timedelta(days=7)
        while len(history) < 12 and week >= window_start:
            snapshot = snapshots[week.isoformat()]
            history.append(
                {
                    "week_start": week.isoformat(),
                    "exempt": week < first,
                    "goals": [
                        asdict(
                            weekly.goal_state(
                                goal,
                                weekly.week_count(snapshot, goal),
                                goal in snapshot.awarded,
                            )
                        )
                        for goal in weekly.WEEK_GOALS
                    ],
                }
            )
            week -= timedelta(days=7)
        current_snapshot = snapshots[current_week.isoformat()]
        return WeeklyState(
            activation=activation_ts,
            current_week=current_week.isoformat(),
            exempt=not weekly.is_counted_week(current_week, activation),
            goals=[
                weekly.goal_state(
                    goal,
                    weekly.week_count(current_snapshot, goal),
                    goal in current_snapshot.awarded,
                )
                for goal in weekly.WEEK_GOALS
            ],
            history=history,
            met_flips=met_flips,
        )

    def reconcile_weekly_awards(
        self, user_id: int, today: Optional[date] = None
    ) -> list[str]:
        """Pay due weekly awards for one activated user across every counted
        week up to ``today``; returns the goals newly paid. Idempotent — the
        composite PK makes repeats no-ops. No-op for never-activated users."""
        now = today or date.today()
        current_week = weekly.week_start(now)
        with self._tx() as conn:
            row = conn.execute(
                "SELECT activated_at FROM weekly_activation WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if row is None:
                return []
            activation = date.fromisoformat(row["activated_at"][:10])
            met_flips: list[str] = []
            week = weekly.first_counted_week(activation)
            while week <= current_week:
                snapshot = self._weekly_snapshot_conn(conn, user_id, week)
                met_flips.extend(
                    self._reconcile_weekly_awards(conn, user_id, snapshot)
                )
                week += timedelta(days=7)
            return met_flips

    def reconcile_all_weekly_awards(self, today: Optional[date] = None) -> None:
        """Startup entry point: pay due weekly awards for every activated user,
        each in its own transaction (same pattern as reconcile_active_rewards)."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT user_id FROM weekly_activation ORDER BY user_id"
            ).fetchall()
        for row in rows:
            self.reconcile_weekly_awards(int(row["user_id"]), today)

    # ---- the weekly summary (R5) ----

    def weekly_summary_facts(self, user_id: int, week: date, today: date) -> SummaryFacts:
        """One user's facts for the week that starts on ``week``. The steps of
        ``today`` do not count, because the day is not over."""
        start, end = week.isoformat(), (week + timedelta(days=6)).isoformat()
        before = (week - timedelta(days=7)).isoformat()
        with self._tx() as conn:
            snapshot = self._weekly_snapshot_conn(conn, user_id, week)
            days = _merge_momentum_day_facts(*_momentum_day_rows(conn, user_id, start, end))
            exercise = conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN date >= ? THEN duration_min END), 0) AS now_min,"
                " COALESCE(SUM(CASE WHEN date < ? THEN duration_min END), 0) AS before_min"
                " FROM exercise_entries WHERE user_id = ? AND date BETWEEN ? AND ?",
                (start, start, user_id, before, end),
            ).fetchone()
            rests = _rest_days(conn, user_id)

        def average(kind: str, last: str, least: int = 0) -> Optional[int]:
            totals = [
                day.value for day in self.list_health_days(user_id, kind, start)
                if day.date <= last and day.value >= least
            ]
            return round(sum(totals) / len(totals)) if len(totals) >= SUMMARY_MIN_DAYS else None

        yesterday = (today - timedelta(days=1)).isoformat()
        return SummaryFacts(
            week=start,
            logged_days=len(records.active_days(days, today)),
            good_days=snapshot.good_days,
            done_quests=snapshot.done_quests,
            exercise_min=int(exercise["now_min"]),
            exercise_before=int(exercise["before_min"]),
            rest_days=sum(start <= day <= min(end, today.isoformat()) for day in rests),
            steps=average("steps", min(end, yesterday)),
            sleep_min=average("sleep", end, MIN_NIGHT_MIN),
        )

    def get_weekly_summary(self, user_id: int, week: date) -> Optional[str]:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT template FROM weekly_summaries WHERE user_id = ? AND week_start = ?",
                (user_id, week.isoformat()),
            ).fetchone()
        return row["template"] if row else None

    def save_weekly_summary(self, user_id: int, week: date, template: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO weekly_summaries (user_id, week_start, template)"
                " VALUES (?, ?, ?)",
                (user_id, week.isoformat(), template),
            )

    # ---- collectibles (r2-completion · S4) ----

    def collectible_facts(self, user_id: int) -> CollectibleFacts:
        """One ownership-scoped snapshot for the collectibles engine: rows
        achievements consumes plus weights, settings, meal dates, one _tx."""
        with self._tx() as conn:
            done_rows = conn.execute(
                "SELECT date, quest_key, domain FROM quests WHERE user_id = ? AND status = 'done' ORDER BY date, id",
                (user_id,),
            ).fetchall()
            quest_rows, log_rows = _momentum_day_rows(conn, user_id)
            exercise_rows = conn.execute(
                "SELECT date, SUM(duration_min) AS duration_min FROM exercise_entries WHERE user_id = ? GROUP BY date",
                (user_id,),
            ).fetchall()
            weight_rows = conn.execute(
                "SELECT id, date, time, weight_kg, created_at FROM weight_entries WHERE user_id = ? ORDER BY date",
                (user_id,),
            ).fetchall()
            meal_rows = conn.execute(
                "SELECT DISTINCT date FROM meal_entries WHERE user_id = ? ORDER BY date",
                (user_id,),
            ).fetchall()
            settings = self._settings_from_conn(user_id, conn)
            rest_days = _days_off(conn, user_id)
        done_quests = [
            AchievementQuestFact(
                date=row["date"], quest_key=row["quest_key"], domain=row["domain"]
            )
            for row in done_rows
        ]
        return CollectibleFacts(
            achievement=AchievementFacts(
                done_quests=done_quests,
                momentum_days=_merge_momentum_day_facts(quest_rows, log_rows),
                exercise_days=[
                    ExerciseDayFacts(
                        date=row["date"], duration_min=int(row["duration_min"])
                    )
                    for row in exercise_rows
                ],
            ),
            weights=[_weight_from_row(row) for row in weight_rows],
            settings=settings,
            meal_days=[row["date"] for row in meal_rows],
            rest_days=rest_days,
        )


def _merge_momentum_day_facts(
    quest_rows: Sequence[sqlite3.Row], log_rows: Sequence[sqlite3.Row]
) -> list[MomentumDayFacts]:
    """Merge bounded quest/log day-row counts into per-date MomentumDayFacts,
    ascending by date. Shared by momentum_facts, achievement_facts, and the
    weekly snapshot gather."""
    by_date: dict[str, MomentumDayFacts] = {}
    for row in quest_rows:
        by_date[row["date"]] = MomentumDayFacts(
            date=row["date"],
            assigned_quests=int(row["assigned"]),
            done_quests=int(row["done_n"]),
        )
    for row in log_rows:
        day = row["date"]
        day_facts = by_date.get(day)
        if day_facts is None:
            day_facts = MomentumDayFacts(date=day)
            by_date[day] = day_facts
        day_facts.log_rows += int(row["n"])
    return sorted(by_date.values(), key=lambda fact: fact.date)


def _delete_imported(
    conn: sqlite3.Connection, user_id: int, kind: str, record_id: str
) -> None:
    """Remove a record that was deleted on the phone. Other kinds are not
    stored, so they match nothing. A workout that the user edited or deleted
    in the app stays as the user left it, and its link stays, so the same
    workout under a new id does not come in again."""
    if kind != "exercise":
        conn.execute(
            "DELETE FROM health_samples"
            " WHERE user_id = ? AND kind = ? AND record_id = ?",
            (user_id, kind, record_id),
        )
        return
    removed = conn.execute(
        "DELETE FROM exercise_entries WHERE id IN"
        f" (SELECT entry.id {_UNEDITED_ENTRY})",
        (user_id, record_id),
    )
    if removed.rowcount:
        conn.execute(
            "DELETE FROM imported_workouts WHERE user_id = ? AND source_key = ?",
            (user_id, record_id),
        )


# The exercise row of one imported workout, if the user has not edited it.
_UNEDITED_ENTRY = (
    "FROM imported_workouts AS source JOIN exercise_entries AS entry"
    " ON entry.id = source.entry_id AND entry.user_id = source.user_id"
    " WHERE source.user_id = ? AND source.source_key = ? AND source.edited = 0"
)


def _overlapping(rows: Iterable[sqlite3.Row], start_s: int) -> Iterator[sqlite3.Row]:
    """The rows that end after ``start_s``. ``rows`` come newest first and
    never overlap each other, so the first row that ends earlier ends the
    search."""
    return takewhile(lambda row: row["end_s"] > start_s, rows)


def _store_sample(
    conn: sqlite3.Connection, user_id: int, sample: HealthSample
) -> None:
    """Store a record so that no two records of a kind overlap: two apps can
    record the same time, and the phone sends a growing total for today and a
    partial total at the edge of its window. The longest steps record wins, and
    the same steps interval again takes the new value. For sleep, the session
    with the most time asleep wins."""
    owner = (user_id, sample.kind)
    if sample.record_id is not None:
        conn.execute(
            "DELETE FROM health_samples"
            " WHERE user_id = ? AND kind = ? AND record_id = ?",
            (*owner, sample.record_id),
        )

    def rank(start_s: int, end_s: int, value: int) -> int:
        return value if sample.kind == "sleep" else end_s - start_s

    interval = (sample.start_s, sample.end_s)
    rows = conn.execute(
        "SELECT start_s, end_s, value FROM health_samples"
        " WHERE user_id = ? AND kind = ? AND start_s < ? ORDER BY start_s DESC",
        (*owner, sample.end_s),
    )
    replaced = [tuple(row) for row in _overlapping(rows, sample.start_s)]
    if any(
        (sample.kind == "sleep" or old[:2] != interval)
        and rank(*old) >= rank(*interval, sample.value)
        for old in replaced
    ):
        return
    conn.executemany(
        "DELETE FROM health_samples WHERE user_id = ? AND kind = ? AND start_s = ?",
        [(*owner, old[0]) for old in replaced],
    )
    conn.execute(
        "INSERT INTO health_samples"
        " (user_id, kind, start_s, end_s, date, value, record_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (*owner, *interval, sample.date, sample.value, sample.record_id),
    )


def _store_workout(
    conn: sqlite3.Connection, user_id: int, workout: ImportedWorkout
) -> None:
    """Add a workout to the exercise log once. A change on the phone reaches
    the log only while the user has not edited or deleted the row in the app.
    A workout that overlaps another imported one is the same workout from a
    second app, so it is dropped."""
    source = (user_id, workout.source_key)
    values = (
        workout.date,
        workout.time,
        workout.exercise_type,
        workout.duration_min,
    )
    rows = conn.execute(
        "SELECT source_key, end_s FROM imported_workouts"
        " WHERE user_id = ? AND start_s < ? ORDER BY start_s DESC",
        (user_id, workout.end_s),
    )
    if any(
        row["source_key"] != workout.source_key
        for row in _overlapping(rows, workout.start_s)
    ):
        return
    known = conn.execute(
        "SELECT entry_id FROM imported_workouts WHERE user_id = ? AND source_key = ?",
        source,
    ).fetchone()
    if known is not None:
        updated = conn.execute(
            "UPDATE exercise_entries"
            " SET date = ?, time = ?, exercise_type = ?, duration_min = ?"
            f" WHERE id IN (SELECT entry.id {_UNEDITED_ENTRY})",
            (*values, *source),
        )
        if updated.rowcount:
            conn.execute(
                "UPDATE imported_workouts SET start_s = ?, end_s = ?"
                " WHERE user_id = ? AND source_key = ?",
                (workout.start_s, workout.end_s, *source),
            )
        return
    cursor = conn.execute(
        "INSERT INTO exercise_entries"
        " (user_id, date, time, exercise_type, duration_min, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, *values, _local_now()),
    )
    conn.execute(
        "INSERT INTO imported_workouts"
        " (user_id, source_key, start_s, end_s, entry_id)"
        " VALUES (?, ?, ?, ?, ?)",
        (*source, workout.start_s, workout.end_s, cursor.lastrowid),
    )


def _rest_days(conn: sqlite3.Connection, user_id: int) -> set[str]:
    rows = conn.execute(
        "SELECT date FROM rest_days WHERE user_id = ?", (user_id,)
    ).fetchall()
    return {row["date"] for row in rows}


def _days_off(conn: sqlite3.Connection, user_id: int) -> set[str]:
    rows = conn.execute(
        "SELECT date FROM quiet_days WHERE user_id = ?", (user_id,)
    ).fetchall()
    return _rest_days(conn, user_id) | {row["date"] for row in rows}


def _insert_quest(
    conn: sqlite3.Connection, user_id: int, date_str: str, draft: Quest
) -> None:
    conn.execute(
        "INSERT INTO quests"
        " (user_id, date, quest_key, domain, title, description,"
        "  xp_value, status, difficulty, source, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            date_str,
            draft.quest_key,
            draft.domain,
            draft.title,
            draft.description,
            draft.xp_value,
            draft.status,
            draft.difficulty,
            draft.source,
            _local_now(),
        ),
    )


def _count_replaced(conn: sqlite3.Connection, user_id: int, date_str: str) -> int:
    marks = ",".join("?" for _ in SWAP_SOURCES)
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM quests"
        " WHERE user_id = ? AND date = ? AND status = 'replaced'"
        f" AND source NOT IN ({marks})",
        (user_id, date_str, *SWAP_SOURCES),
    ).fetchone()
    return int(row["n"])


def _swap_quests(
    conn: sqlite3.Connection,
    user_id: int,
    swaps: Sequence[tuple[int, Quest]],
    source: str,
) -> None:
    """Replace each old row with its draft. A quest that is no longer open
    stays, so two requests at the same time cannot add a fourth quest."""
    for quest_id, draft in swaps:
        left = conn.execute(
            "UPDATE quests SET status = 'replaced', source = ?"
            " WHERE id = ? AND user_id = ? AND status = 'open'",
            (source, quest_id, user_id),
        )
        if left.rowcount:
            _insert_quest(conn, user_id, draft.date, draft)


def _momentum_day_rows(
    conn: sqlite3.Connection,
    user_id: int,
    start: Optional[str] = None,
    end: Optional[str] = None,
) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    """Quest and log-table day-row counts for one user, optionally bounded to
    [start, end] inclusive (shared by momentum_facts and achievement_facts).
    Returns ``(quest_rows, log_rows)``: quest rows carry ``assigned`` and
    ``done_n``; log rows carry ``n``. Callers merge both into
    MomentumDayFacts."""
    bounds = ""
    params: tuple[Any, ...] = (user_id,)
    if start is not None and end is not None:
        bounds = " AND date BETWEEN ? AND ?"
        params = (user_id, start, end)
    quest_rows = conn.execute(
        "SELECT date,"
        " SUM(CASE WHEN status != 'replaced' THEN 1 ELSE 0 END)"
        "   AS assigned,"
        " SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_n"
        f" FROM quests WHERE user_id = ?{bounds} GROUP BY date",
        params,
    ).fetchall()
    log_rows: list[sqlite3.Row] = []
    for table in (
        "weight_entries",
        "exercise_entries",
        "meal_entries",
        "mood_entries",
        "habit_entries",
    ):
        log_rows.extend(
            conn.execute(
                f"SELECT date, COUNT(*) AS n FROM {table}"
                f" WHERE user_id = ?{bounds} GROUP BY date",
                params,
            ).fetchall()
        )
    return quest_rows, log_rows


async def run_db(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run a synchronous Database method on a thread so callers stay async."""
    return await asyncio.to_thread(func, *args, **kwargs)


def _code_owner(conn: sqlite3.Connection, code_hash: str) -> Optional[User]:
    """The user who made a friend code that has not expired."""
    row = conn.execute(
        "SELECT users.* FROM friend_codes"
        " JOIN users ON users.id = friend_codes.user_id"
        " WHERE friend_codes.code_hash = ? AND friend_codes.expires_at > ?",
        (code_hash, _utc_now()),
    ).fetchone()
    return _user_from_row(row) if row is not None else None


def _delete_between(
    conn: sqlite3.Connection, table: str, user_id: int, friend_id: int
) -> int:
    """Delete the rows of a friend table in both directions; the row count."""
    return conn.execute(
        f"DELETE FROM {table} WHERE (user_id = ? AND friend_id = ?)"
        " OR (user_id = ? AND friend_id = ?)",
        (user_id, friend_id, friend_id, user_id),
    ).rowcount


def _delete_old_shares(conn: sqlite3.Connection, day: date) -> None:
    oldest = day - timedelta(days=MEAL_SHARE_DAYS)
    conn.execute("DELETE FROM meal_shares WHERE sent_on < ?", (oldest.isoformat(),))


def _are_friends(conn: sqlite3.Connection, user_id: int, friend_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM friends WHERE user_id = ? AND friend_id = ?",
        (user_id, friend_id),
    ).fetchone() is not None


def _user_from_row(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        password_hash=row["password_hash"],
        salt=row["salt"],
        created_at=row["created_at"],
        email=row["email"],
    )


def _reset_token_from_row(row: sqlite3.Row) -> ResetToken:
    return ResetToken(
        id=row["id"],
        user_id=row["user_id"],
        token_hash=row["token_hash"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
    )


def _session_from_row(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"],
        user_id=row["user_id"],
        token_hash=row["token_hash"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
    )


def _weight_from_row(row: sqlite3.Row) -> WeightEntry:
    return WeightEntry(
        id=row["id"],
        date=row["date"],
        weight_kg=row["weight_kg"],
        created_at=row["created_at"],
        time=row["time"],
    )


def _exercise_from_row(row: sqlite3.Row) -> ExerciseEntry:
    return ExerciseEntry(
        id=row["id"],
        date=row["date"],
        time=row["time"],
        exercise_type=row["exercise_type"],
        duration_min=row["duration_min"],
        created_at=row["created_at"],
    )


def _meal_from_row(row: sqlite3.Row) -> MealEntry:
    return MealEntry(
        id=row["id"],
        date=row["date"],
        time=row["time"],
        calories=row["calories"],
        description=row["description"],
        created_at=row["created_at"],
        nutrients=from_text(row["nutrients"]),
    )


def _saved_meal_from_row(row: sqlite3.Row) -> SavedMeal:
    return SavedMeal(
        id=row["id"],
        name=row["name"],
        calories=row["calories"],
        nutrients=from_text(row["nutrients"]),
    )


def _mood_from_row(row: sqlite3.Row) -> MoodEntry:
    return MoodEntry(
        id=row["id"],
        date=row["date"],
        time=row["time"],
        mood=row["mood"],
        note=row["note"],
        created_at=row["created_at"],
    )


def _habit_from_row(row: sqlite3.Row) -> HabitEntry:
    return HabitEntry(
        id=row["id"],
        date=row["date"],
        time=row["time"],
        habit_type=row["habit_type"],
        created_at=row["created_at"],
    )


def _subscription_from_row(row: sqlite3.Row) -> PushSubscription:
    return PushSubscription(
        id=row["id"],
        endpoint=row["endpoint"],
        p256dh=row["p256dh"],
        auth=row["auth"],
        created_at=row["created_at"],
    )


def _quest_from_row(row: sqlite3.Row) -> Quest:
    return Quest(
        id=row["id"],
        date=row["date"],
        quest_key=row["quest_key"],
        domain=row["domain"],
        title=row["title"],
        description=row["description"],
        xp_value=row["xp_value"],
        status=row["status"],
        difficulty=row["difficulty"],
        source=row["source"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
    )


def _optional_float(value: Optional[str]) -> Optional[float]:
    if value is None or value == "":
        return None
    return float(value)


def _optional_int(value: Optional[str]) -> Optional[int]:
    if value is None or value == "":
        return None
    return int(value)


def _optional_str(value: Optional[str]) -> Optional[str]:
    if value is None or value == "":
        return None
    return value


def _optional_json_list(value: Optional[str]) -> list[str]:
    """Parse a settings k/v JSON-list value; absent/empty -> [] and a
    malformed value degrades to [] so a legacy row can never break reads."""
    if value is None or value == "":
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _settings_value(value: Any) -> str:
    """Settings k/v string form: JSON for list values so they round-trip with
    order intact; plain str for everything else (bools/floats keep the form
    the existing readers already parse)."""
    if isinstance(value, list):
        return json.dumps(value)
    return str(value)


def _optional_bool(value: Optional[str]) -> bool:
    """Parse the settings k/v boolean representation; absent/empty -> False."""
    if value is None or value == "":
        return False
    return value.strip().lower() == "true"


def _shop_purchases(conn: sqlite3.Connection, user_id: int) -> list[ShopPurchase]:
    rows = conn.execute(
        "SELECT item, price, in_use FROM shop_purchases WHERE user_id = ?", (user_id,)
    ).fetchall()
    return [ShopPurchase(row["item"], row["price"], bool(row["in_use"])) for row in rows]


def _use_item(conn: sqlite3.Connection, user_id: int, item: ShopItem, in_use: bool) -> bool:
    cursor = conn.execute(
        "UPDATE shop_purchases SET in_use = ? WHERE user_id = ? AND item = ?",
        (int(in_use), user_id, item.key),
    )
    if in_use and cursor.rowcount:
        conn.executemany(
            "UPDATE shop_purchases SET in_use = 0 WHERE user_id = ? AND item = ?",
            [(user_id, other) for other in shop.rivals(item)],
        )
    return cursor.rowcount > 0


def _local_now() -> str:
    """Host-local wall-clock timestamp for persisted event times."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    """Host-local today's date (YYYY-MM-DD) for "today's entry" semantics."""
    return datetime.now().strftime("%Y-%m-%d")


def _utc_now() -> str:
    """UTC wall-clock timestamp for identity rows and session expiry."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
