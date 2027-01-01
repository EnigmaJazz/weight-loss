"""Dataclasses for the weight-loss tracker's structured state."""

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Optional


@dataclass
class User:
    id: int
    username: str
    password_hash: str
    salt: str
    created_at: str
    email: Optional[str] = None


@dataclass
class Session:
    id: int
    user_id: int
    token_hash: str
    created_at: str
    expires_at: str


@dataclass
class ResetToken:
    """A one-time password-reset token row; only the SHA-256 hash is stored."""

    id: int
    user_id: int
    token_hash: str
    created_at: str
    expires_at: str


@dataclass
class WeightEntry:
    id: int
    date: str
    weight_kg: float
    created_at: str
    time: Optional[str] = None


@dataclass
class ExerciseEntry:
    """One logged exercise row; multiple rows per user per date are allowed."""

    id: int
    date: str
    exercise_type: str
    duration_min: int
    created_at: str
    time: Optional[str] = None


@dataclass
class Nutrients:
    """The nutrients in a whole meal, in grams. None means not known."""

    protein: Optional[float] = None
    carbs: Optional[float] = None
    sugar: Optional[float] = None
    fat: Optional[float] = None
    saturates: Optional[float] = None
    fibre: Optional[float] = None
    salt: Optional[float] = None


@dataclass
class MealEntry:
    """One logged meal row; multiple rows per user per date are allowed."""

    id: int
    date: str
    calories: float
    created_at: str
    time: Optional[str] = None
    description: Optional[str] = None
    nutrients: Optional[Nutrients] = None


@dataclass
class SavedMeal:
    """A meal that the user repeats, with the calories that the user set."""

    id: int
    name: str
    calories: float
    nutrients: Optional[Nutrients] = None


@dataclass
class MoodEntry:
    """One logged mood check-in row; multiple rows per user per date are
    allowed. ``mood`` is an integer from 1 through 5 and ``note`` an optional
    free-text field of at most 500 characters (both validated in routes.py)."""

    id: int
    date: str
    mood: int
    created_at: str
    note: Optional[str] = None
    time: Optional[str] = None


@dataclass
class HabitEntry:
    """One logged habit check-in row from the fixed v1 catalogue; multiple
    rows per user per date are allowed."""

    id: int
    date: str
    habit_type: str
    created_at: str
    time: Optional[str] = None


@dataclass
class PushSubscription:
    id: int
    endpoint: str
    p256dh: str
    auth: str
    created_at: str


@dataclass
class PushResult:
    """The result of one push to several subscriptions: how many the push
    services accepted, and the endpoints that they report as expired."""

    sent: int
    expired: list[str] = field(default_factory=list)


@dataclass
class ActiveCheckpoint:
    """One earned reward checkpoint (threshold reached by latest weight)."""

    percent: int
    threshold_kg: float
    earned_at: Optional[str] = None


@dataclass
class RewardState:
    """Derived checkpoint state for the latest weight against start/target."""

    start_kg: Optional[float] = None
    target_kg: Optional[float] = None
    current_kg: Optional[float] = None
    active: list[ActiveCheckpoint] = field(default_factory=list)
    earned_count: int = 0
    next_checkpoint: Optional[tuple[int, float]] = None
    progress_to_next: float = 0.0


@dataclass
class StreakState:
    """Derived stateless streak counts for one user (never persisted)."""

    weight_weeks: int = 0
    exercise_weeks: int = 0
    meal_days: int = 0


@dataclass
class WeightDisplay:
    """Typed multi-unit presentation of one weight value."""

    weight_kg: float
    lb: float
    stone: int
    stone_lb: float
    bmi: Optional[float]


@dataclass
class AppSettings:
    target_weight: Optional[float] = None
    target_bmi: Optional[float] = None  # BMI goal; resolved to kg on read
    tip_time: str = "09:00"
    reminder_time: str = "20:00"
    reminder_weekday: Optional[int] = 0  # Monday=0 ... Sunday=6
    exercise_time: str = "17:00"
    summary_push: bool = True  # the Sunday message about the weekly summary
    start_weight_override: Optional[float] = None
    height_cm: Optional[float] = None
    weight_unit: str = "kg"  # preferred input unit: "kg" | "st-lb"
    height_unit: str = "cm"  # preferred input unit: "cm" | "ft-in"
    target_unit: str = "kg"  # preferred target input unit: "kg" | "st-lb"
    weight_display: str = "lb"  # display preference: "lb" | "st-lb"
    theme: str = "system"  # per-user theme: "system" | "light" | "dark"
    accent: str = "green"  # per-user accent: "purple" | "teal" | "blue" | "green" | "orange"
    onboarding_complete: bool = False  # wizard finished (flag lands Phase 3)
    # Goals & lifestyle (user-onboarding): all optional. Lists round-trip as
    # JSON (order preserved); primary_goal and activity_level are allowlisted
    # in constants.py and validated in routes.py.
    primary_goal: Optional[str] = None
    secondary_goals: list[str] = field(default_factory=list)
    health_domains: list[str] = field(default_factory=list)
    activity_level: Optional[str] = None
    # The town for the sky, rounded to about 10 km; all None without a town.
    sky_town: Optional[str] = None
    sky_lat: Optional[float] = None
    sky_lon: Optional[float] = None

    def time_for(self, notif_type: str) -> str:
        """Scheduled "HH:MM" for a notification type ("" disables it)."""
        times = {
            "tip": self.tip_time,
            "reminder": self.reminder_time,
            "exercise": self.exercise_time,
        }
        return times.get(notif_type, "")

    def weekday_for(self, notif_type: str) -> Optional[int]:
        """Fixed weekday (0=Mon .. 6=Sun) for weekly types; None for daily."""
        if notif_type == "reminder":
            return self.reminder_weekday
        return None


@dataclass
class Quest:
    """One persisted daily quest row (owner id omitted, entry-style)."""

    id: int
    date: str
    quest_key: str
    domain: str
    title: str
    description: str
    xp_value: int
    status: str
    difficulty: str
    source: str
    created_at: str
    completed_at: Optional[str] = None


@dataclass(frozen=True)
class QuestSpec:
    """One row of the quest catalogue (quest_catalogue.py).

    ``effort`` is 0 (easy) to 2 (hard). ``moves`` marks a quest that needs body
    movement. ``habit`` or ``exercise_types`` name the entry that completes the
    quest by itself: that habit, or ``minutes`` of those types of exercise.
    ``staple`` marks a quest that must come often, because its levels or an
    achievement need it. ``quiet`` marks a quest that fits a quiet day: no
    movement, food or weight, and right for somebody who is unwell."""

    key: str
    domain: str
    title: str
    description: str
    xp_value: int
    size: str
    effort: int = 0
    minutes: int = 1
    moves: bool = False
    goals: tuple[str, ...] = ()
    health_domains: tuple[str, ...] = ()
    habit: Optional[str] = None
    exercise_types: tuple[str, ...] = ()
    staple: bool = False
    quiet: bool = False


@dataclass
class DayLimit:
    """The highest effort that the app gives today, and the reason if it is
    lower than usual (day_limit.py)."""

    effort: int
    reason: Optional[str] = None


@dataclass
class QuestPlan:
    """What decides the quests of one user's day: the scores and levels, the
    limit, and the keys that the app may not give (``avoid``)."""

    limit: DayLimit
    quiet: bool
    recovering: bool
    tracks_steps: bool
    weights: dict[str, float]
    levels: dict[str, str]
    avoid: set[str]


@dataclass
class CoachOffer:
    """One change that the coach offers (coach.py). ``kind`` is "swap" (to
    ``key``), "level" (to ``level``) or "quiet". Nothing changes before the tap."""

    kind: str
    quest_id: Optional[int] = None
    old_title: Optional[str] = None
    title: Optional[str] = None
    key: Optional[str] = None
    level: Optional[str] = None


@dataclass
class CoachAnswer:
    """What the user reads after a message to the coach. ``kind`` is "none",
    "body", "eating" or "urgent"."""

    kind: str
    reply: str
    offer: Optional[CoachOffer] = None


@dataclass
class QuestDetectionFacts:
    """Detection-relevant facts for one user+date gathered from the log
    tables. has_mood/has_habit come from the mood/habit tables (S3); the
    habit side is HABIT_TYPES-driven — only catalogue habit rows qualify."""

    date: str
    has_weight: bool = False
    exercise_min: int = 0
    has_meal: bool = False
    has_mood: bool = False
    has_habit: bool = False
    has_any_entry: bool = False
    steps: int = 0
    habits: frozenset[str] = frozenset()
    exercise_by_type: dict[str, int] = field(default_factory=dict)


@dataclass
class NotificationDay:
    """What the scheduler knows about one user's day when it picks a message."""

    day: date
    facts: QuestDetectionFacts
    rests: bool = False  # a planned rest day or a quiet day
    open_quests: list[Quest] = field(default_factory=list)
    quiet: bool = False


@dataclass
class XpState:
    """Derived XP state for one user (never persisted), mirroring the
    derived-not-persisted pattern of StreakState/RewardState."""

    level: int
    title: str
    total_xp: int
    xp_into_next: int
    next_level_at: int


@dataclass
class MomentumDayFacts:
    """Per-date momentum facts for one user gathered from the quest and log
    tables. ``assigned_quests`` counts current assignments (replaced rows are
    not current); ``done_quests`` counts done quests; ``log_rows`` counts the
    user's weight/exercise/meal/mood/habit rows for the date."""

    date: str
    assigned_quests: int = 0
    done_quests: int = 0
    log_rows: int = 0


@dataclass
class PlantQuest:
    """One finished quest: the colour and the title of one flower."""

    domain: str
    title: str


@dataclass
class DailyPlant:
    """The plant of one Great Day for the island: its finished quests and a
    fixed ``spot``, which the plant keeps until a new one takes it."""

    date: str
    spot: int
    quests: list[PlantQuest]


@dataclass(frozen=True)
class DoneQuests:
    """The finished quests of one domain: how many, and the time of the last one."""

    count: int
    last: str


@dataclass(frozen=True)
class ValleySpec:
    """One place of the valley and the quest areas (domains) that build it."""

    key: str
    name: str
    domains: tuple[str, ...]


@dataclass(frozen=True)
class ValleyPlace:
    """One place for one user. ``next_at`` is the number of finished quests that
    starts the next level, or None at the last level."""

    key: str
    name: str
    domains: tuple[str, ...]
    done: int
    level: int
    next_at: Optional[int]


@dataclass(frozen=True)
class ValleyAnimal:
    """One animal that can visit the valley, and the place that it visits. It
    comes only when its batch is released (constants.CONTENT_BATCH)."""

    key: str
    name: str
    place: str
    batch: int = 1


@dataclass(frozen=True)
class ShopItem:
    """One thing in the shop. ``slot`` is where the fox wears it, or "valley". It
    is for sale only when its batch is released (constants.CONTENT_BATCH)."""

    key: str
    name: str
    slot: str
    price: int
    batch: int = 1


@dataclass(frozen=True)
class ShopPurchase:
    """One thing that a user bought, with the price of that day."""

    item: str
    price: int
    in_use: bool


@dataclass(frozen=True)
class ShopRow:
    """One thing in the shop as one user sees it."""

    key: str
    name: str
    slot: str
    price: int
    owned: bool
    in_use: bool


@dataclass
class MomentumState:
    """Derived 21-day momentum state for one user (never persisted), mirroring
    the derived-not-persisted pattern of StreakState/RewardState."""

    today_tier: str
    successful_days: int
    window_days: int
    is_successful_today: bool


@dataclass
class AchievementQuestFact:
    """One done quest row for the achievements engine (date = quest.date)."""

    date: str
    quest_key: str
    domain: str
    title: str = ""


@dataclass
class ExerciseDayFacts:
    """One user's summed exercise minutes for one local date."""

    date: str
    duration_min: int = 0


@dataclass
class AchievementFacts:
    """Facts the pure achievements engine consumes: one per-user snapshot
    gathered in a single database read (never persisted)."""

    done_quests: list[AchievementQuestFact] = field(default_factory=list)
    momentum_days: list[MomentumDayFacts] = field(default_factory=list)
    exercise_days: list[ExerciseDayFacts] = field(default_factory=list)


@dataclass
class AchievementState:
    """One derived achievement state (never persisted)."""

    key: str
    title: str
    earned: bool
    unlocked_at: Optional[str] = None


@dataclass
class WeeklySnapshot:
    """One user's per-week facts gathered in a single transaction (never
    persisted): done quests, successful days, and goals already paid."""

    week: str  # ISO date of the week's Monday
    done_quests: int = 0
    good_days: int = 0
    awarded: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class SummaryFacts:
    """What the weekly summary knows about one week. The averages are None when
    there are too few days."""

    week: str  # ISO date of the week's Monday
    logged_days: int = 0
    good_days: int = 0
    done_quests: int = 0
    exercise_min: int = 0
    exercise_before: int = 0  # in the week before
    rest_days: int = 0
    steps: Optional[int] = None  # a day
    sleep_min: Optional[int] = None  # a night


@dataclass
class WeeklyGoalState:
    """One weekly objective's derived status for the API surface."""

    goal: str
    current: int
    target: int
    met: bool
    awarded: bool


@dataclass
class WeeklyState:
    """The full GET /api/weekly response state for one user (never persisted):
    activation stamp, current-week progress, bounded 12-week history, and the
    goals newly paid by the read that produced it."""

    activation: Optional[str]
    current_week: str
    exempt: bool
    goals: list[WeeklyGoalState]
    history: list[dict[str, Any]]
    met_flips: list[str]


@dataclass
class CollectibleFacts:
    """Facts the pure collectibles engine consumes (never persisted): the
    achievements snapshot plus weight history, settings, meal-day and rest-day
    dates."""

    achievement: AchievementFacts = field(default_factory=AchievementFacts)
    weights: list[WeightEntry] = field(default_factory=list)
    settings: Optional[AppSettings] = None
    meal_days: list[str] = field(default_factory=list)
    rest_days: set[str] = field(default_factory=set)


@dataclass
class CollectibleState:
    """One derived collectible token (never persisted); ``how`` tells the user
    how to earn it."""
    key: str
    title: str
    how: str
    earned: bool
    unlocked_at: Optional[str] = None


# ---- health import (R4) ----


@dataclass
class HealthSample:
    """One imported steps or sleep record over [start_s, end_s), in epoch
    seconds. ``value`` is a step count or the minutes asleep."""

    kind: str
    date: str
    start_s: int
    end_s: int
    value: int
    record_id: Optional[str] = None


@dataclass
class ImportedWorkout:
    """One imported workout. ``source_key`` identifies it when it is resent."""

    source_key: str
    date: str
    time: str
    start_s: int
    end_s: int
    exercise_type: str
    duration_min: int


@dataclass
class HealthImport:
    """The usable content of one import payload. ``deleted`` holds
    (type, record id) pairs; ``skipped`` counts the unusable items."""

    samples: list[HealthSample] = field(default_factory=list)
    workouts: list[ImportedWorkout] = field(default_factory=list)
    deleted: list[tuple[str, str]] = field(default_factory=list)
    skipped: int = 0


@dataclass
class DayTotal:
    """One total per calendar day (steps or minutes asleep)."""

    date: str
    value: int


@dataclass
class ImportKey:
    """The state of a user's import key; the key itself is never stored."""

    created_at: str
    last_used_at: Optional[str] = None


# ---- personal records (R4) ----


@dataclass
class PersonalRecord:
    """One best value (never persisted). ``date`` is the day it was set, the
    Monday of a week record, or the first day of a streak."""

    key: str
    value: int
    date: str


@dataclass
class ActiveWeek:
    """The number of active days in the week that starts on ``week_start``."""

    week_start: str
    active_days: int


# ---- public access ----


@dataclass
class Attempts:
    """The attempts of one limiter key and the time of the last one."""

    count: int
    last: float


# ---- natural-language logging ----


@dataclass
class PhotoFood:
    """One food that the model found in a photo of a recipe or a plate: its
    weight and calories in the whole recipe or on the plate."""

    name: str
    grams: int
    kcal: int
    nutrients: Optional[Nutrients] = None  # in that weight; only for a recipe


@dataclass
class Weather:
    """The weather of one place, as the app draws it."""

    sky: str  # a value of weather.SKIES
    wind_kmh: int


@dataclass
class Town:
    """One result of the search for a town. The place is good to about 10 km."""

    name: str
    area: str  # "Staffordshire, England, United Kingdom"
    lat: float
    lon: float


@dataclass
class PacketFood:
    """One food in a packet, from Open Food Facts. The calories and the nutrients
    (grams) are for 100 ``unit``; None means that the list has no value.
    ``packet_list.py`` stores the fields in this order."""

    name: str
    brand: str
    unit: str  # "g" or "ml"
    pack: Optional[float]  # the amount in the whole packet
    serving: Optional[float]
    kcal: float
    protein: Optional[float]
    carbs: Optional[float]
    sugar: Optional[float]
    fat: Optional[float]
    saturates: Optional[float]
    fibre: Optional[float]
    salt: Optional[float]
    doubtful: bool = False  # the calories do not fit the nutrients


@dataclass
class RecipeReading:
    """What the model read in a recipe photo, for the user to check.
    ``printed_kcal`` is for one portion; None means that the photo has none."""

    title: str
    servings: Optional[int]
    printed_kcal: Optional[float]
    ingredients: list[PhotoFood]
    left_out: int = 0


@dataclass
class TextLine:
    """One line of text that recipe_ocr.py found in a photo. The corners of
    ``box`` go from the top left, clockwise, in pixels."""

    text: str
    box: list[tuple[int, int]]
    score: float = 1.0
    gap: bool = False  # more white space than usual above it

    @property
    def x(self) -> int:
        return self.box[0][0]

    @property
    def y(self) -> int:
        return self.box[0][1]

    @property
    def bottom(self) -> int:
        return max(y for _, y in self.box)

    @property
    def high(self) -> int:
        return max(self.box[3][1] - self.y, 1)


@dataclass
class RecipeParts:
    """Which text lines hold which part of a recipe, as line numbers."""

    title: list[int] = field(default_factory=list)
    servings: list[int] = field(default_factory=list)
    calories: list[int] = field(default_factory=list)
    ingredients: list[list[int]] = field(default_factory=list)
    left_out: list[int] = field(default_factory=list)  # possibly an ingredient


@dataclass
class LineCrop:
    """An enlarged picture of some text lines of block number ``block``.
    ``first`` and ``last``: it holds the start and the end of its column."""

    block: int
    lines: list[int]
    first: bool
    last: bool


@dataclass
class CheckedText:
    """One ingredient after the comparison of the two readings. ``other`` is the
    reading that was not chosen: None when both agree, "" when it saw nothing."""

    text: str
    other: Optional[str] = None


@dataclass
class CheckedFood(CheckedText):
    """An ingredient with its weight and calories for both readings. None means
    that the model gave no usable number."""

    food: Optional[PhotoFood] = None
    other_food: Optional[PhotoFood] = None
    ask: bool = False  # the user must choose between the two readings
    check_weight: bool = False  # the food does not weigh what the text says


@dataclass
class CheckedRecipe:
    """A recipe that was read two times. An ``other_`` value is the second
    reading where it differs. ``left_out`` holds lines near the ingredients that
    are possibly an ingredient, and ``unused`` counts foods without a usable
    number. ``read_twice`` is False for the single reading."""

    title: str
    servings: Optional[int] = None
    other_servings: Optional[int] = None
    printed_kcal: Optional[int] = None
    other_printed_kcal: Optional[int] = None
    ingredients: list[CheckedFood] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    unused: int = 0
    read_twice: bool = True


@dataclass
class RecipeJob:
    """A recipe photo that the server reads in the background. ``state`` is
    "reading", "ready", "nothing" (no recipe in the photo) or "failed". ``date``
    and ``time`` are for the meal. It is only in memory."""

    id: str
    date: str
    time: Optional[str]
    state: str = "reading"
    recipe: Optional[CheckedRecipe] = None
    seen: bool = False  # the app showed the result, so no notification is necessary


@dataclass
class PlateReading:
    """What the model saw on a plate, for the user to check. ``weighed`` is
    False when the weights are the model's guess."""

    foods: list[PhotoFood]
    weighed: bool


@dataclass
class ProposedEntry:
    """One entry that the model found in a sentence, for the user to check.
    ``kind`` names the fields that apply. None in such a field, or in ``date``,
    means that the text did not state it and the user must fill it in."""

    kind: str
    date: Optional[str]
    exercise_type: Optional[str] = None
    duration_min: Optional[int] = None
    calories: Optional[float] = None
    calories_estimated: bool = False
    description: Optional[str] = None
    saved_meal: Optional[str] = None  # the saved meal that gave the calories
    weight_kg: Optional[float] = None
    mood: Optional[int] = None
    habit_type: Optional[str] = None
    nutrients: Optional[Nutrients] = None  # only from a saved meal


# ---- friends (R10) ----


@dataclass
class FriendChoices:
    """What one user chose about one friend. Only that user sees it."""

    share_activity: bool = False
    paused: bool = False
    cheer_push: bool = True


@dataclass
class FriendLink:
    """One friendship from the side of one user. ``cheer`` is the key of the
    cheer that the friend sent today; ``cheered`` tells that the user sent one."""

    friend_id: int
    username: str
    since: str
    mine: FriendChoices
    friend_shares_activity: bool
    friend_paused: bool
    cheer: Optional[str] = None
    cheered: bool = False


@dataclass
class SharedMeal:
    """A meal that a friend sent and that waits for an answer. It is a copy of
    the entry at the time of the send, with the calories of one portion."""

    id: int
    username: str
    name: str
    calories: float
    date: str
    time: Optional[str]


@dataclass
class FriendActivity:
    """The exercise of this week, for a friend who may see it."""

    active_days: int
    minutes: int


@dataclass
class FriendProgress:
    """All that a friend sees of a user's progress. Do not add weight, food,
    mood, sleep, notes, quest titles, or anything that shows a bad day."""

    level: int
    title: str
    quests_done: int
    plants: int
    activity: Optional[FriendActivity]


@dataclass
class SharedPlant:
    """The plant of this week that two friends grow, and the number of their
    weekly plants that came into bloom. ``quests_left`` starts the next stage;
    it is None when the plant is in bloom."""

    stage: int
    grown: int
    quests_left: Optional[int]


@dataclass
class FriendView:
    """One row of the friend list, as the API sends it."""

    id: int
    username: str
    mine: FriendChoices
    progress: Optional[FriendProgress]
    plant: Optional[SharedPlant]
    cheer: Optional[str]
    cheered: bool
