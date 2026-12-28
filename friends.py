"""Friends (R10), pure — no I/O. What one friend may see of another.

``progress`` is the only place that turns a user's facts into data for a friend.
It returns named fields, so a new fact never reaches a friend by accident. Quest
titles, dates, quiet days and missed days stay private, because they can show
weight, food, mood or illness. The one exception is a meal that the user sends to
one friend by hand (``Database.add_meal_share``); it is not part of the progress.
"""

from collections import Counter
from datetime import date
from typing import Iterable, Optional, Sequence

import momentum
import weekly
import xp
from constants import DAILY_PLANT_SPOTS
from models import (
    AchievementFacts,
    FriendActivity,
    FriendLink,
    FriendProgress,
    FriendView,
    SharedPlant,
)

# The fixed list of cheers. There is no free text between users.
CHEERS: dict[str, str] = {
    "great": "Great work today!",
    "proud": "I am proud of you!",
    "plant": "Your plant looks lovely!",
    "step": "One step at a time. You can do this!",
    "kind": "Be kind to yourself today.",
    "side": "I am on your side.",
}

# The finished quests of both friends in one week that start each stage.
PLANT_STAGES: tuple[int, ...] = (1, 7, 14, 20)


def shared_plant(days: Iterable[date], since: date, today: date) -> SharedPlant:
    """The plant that two friends grow together. ``days`` holds the date of each
    finished quest of both. Quests from before the friendship do not count, because
    they would show the friend a day that was not shared. Each week starts a new
    plant, and every plant that came into bloom stays."""
    this_week = weekly.week_start(today)
    weeks = Counter(weekly.week_start(day) for day in days if since <= day <= today)
    done = weeks[this_week]
    return SharedPlant(
        stage=sum(done >= least for least in PLANT_STAGES),
        grown=sum(count >= PLANT_STAGES[-1] for count in weeks.values()),
        quests_left=next((least - done for least in PLANT_STAGES if done < least), None),
    )


def progress(
    facts: AchievementFacts, total_xp: int, share_activity: bool, today: date
) -> FriendProgress:
    """The part of one user's progress that a friend sees."""
    level = xp.level_from_xp(total_xp)
    today_text = today.isoformat()
    great_days = sum(
        momentum.classify_day(day) == momentum.TIER_GREAT for day in facts.momentum_days
    )
    activity: Optional[FriendActivity] = None
    if share_activity:
        monday = weekly.week_start(today).isoformat()
        week = [
            day.duration_min
            for day in facts.exercise_days
            if monday <= day.date <= today_text and day.duration_min > 0
        ]
        activity = FriendActivity(active_days=len(week), minutes=sum(week))
    return FriendProgress(
        level=level,
        title=xp.title_for_level(level),
        quests_done=sum(quest.date == today_text for quest in facts.done_quests),
        plants=min(great_days, DAILY_PLANT_SPOTS),
        activity=activity,
    )


def view(
    link: FriendLink,
    own_facts: AchievementFacts,
    friend_facts: AchievementFacts,
    friend_xp: int,
    today: date,
) -> FriendView:
    """One friend for the friend list. A friend who paused shows no progress and
    no plant, and nothing says why. A cheer that they sent today stays."""
    seen: Optional[FriendProgress] = None
    plant: Optional[SharedPlant] = None
    if not link.friend_paused:
        seen = progress(friend_facts, friend_xp, link.friend_shares_activity, today)
        quests: Sequence[date] = [
            date.fromisoformat(quest.date)
            for quest in (*own_facts.done_quests, *friend_facts.done_quests)
        ]
        plant = shared_plant(quests, date.fromisoformat(link.since), today)
    return FriendView(
        id=link.friend_id,
        username=link.username,
        mine=link.mine,
        progress=seen,
        plant=plant,
        cheer=CHEERS.get(link.cheer or ""),
        cheered=link.cheered,
    )
