"""Pure parser for health data pushed by a phone (R4) — no I/O.

The payload is the JSON of the "HC Webhook" export app for Android Health
Connect: ``steps``, ``sleep`` and ``exercise`` lists plus ``deleted``. Lists of
other data types are ignored. A steps item may also carry a plain ``date`` in
place of the two times, which an iOS Shortcut can build.

One bad item never rejects the payload: the app would send the same payload
again for ever. The parser counts it in ``skipped`` and continues.
"""

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any, Callable, Iterator, Mapping, Optional
from zoneinfo import ZoneInfo

from constants import (
    IMPORT_EXERCISE_TYPES,
    IMPORT_MAX_INTERVAL_HOURS,
    IMPORT_MAX_STEPS,
    IMPORT_MIN_WORKOUT_MIN,
    IMPORT_SLEEP_AWAKE_STAGES,
)
from models import HealthImport, HealthSample, ImportedWorkout

_MAX_INTERVAL_S = IMPORT_MAX_INTERVAL_HOURS * 3600
# Tolerates a phone clock that runs ahead, and today's end as a day's end.
_MAX_AHEAD_S = 24 * 3600

# What a malformed item raises: a missing key, a wrong type, a value out of
# range, or a number too large for a date.
_ITEM_ERRORS = (KeyError, TypeError, ValueError, OverflowError)


def parse_payload(payload: Mapping[str, Any], now: datetime) -> HealthImport:
    """Every usable record of one payload. The phone's zone decides the
    calendar day of a record; without one, the zone of this server does."""
    zone = _payload_zone(payload.get("timezone"))
    result = HealthImport()

    def collect(key: str, parse: Callable[[Mapping[str, Any]], Any]) -> Iterator[Any]:
        items = payload.get(key)
        if not isinstance(items, list):
            return
        for item in items:
            try:
                yield parse(item)
            except _ITEM_ERRORS:
                result.skipped += 1

    result.samples.extend(collect("steps", lambda item: _steps(item, zone, now)))
    result.samples.extend(collect("sleep", lambda item: _sleep(item, zone, now)))
    result.workouts.extend(collect("exercise", lambda item: _workout(item, zone, now)))
    result.deleted.extend(
        collect("deleted", lambda item: (_text(item["type"]), _text(item["id"])))
    )
    return result


def _payload_zone(name: Any) -> Optional[tzinfo]:
    """The phone's zone, or None for the server's own zone (datetime reads None
    as local time and applies daylight saving per date). The app writes "UTC"
    when it does not tell the zone, so that is None too."""
    if isinstance(name, str) and name not in ("", "UTC"):
        try:
            return ZoneInfo(name)
        # ZoneInfoNotFoundError is a KeyError; an odd key can hit the file system.
        except (KeyError, ValueError, OSError):
            pass
    return None


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("expected text")
    value.encode()  # half of a surrogate pair is not storable: ValueError
    return value


def _instant(value: Any) -> datetime:
    parsed = datetime.fromisoformat(_text(value))
    if parsed.tzinfo is None:
        raise ValueError("time needs an offset")
    return parsed.astimezone(timezone.utc)


def _interval(start: datetime, end: datetime, now: datetime) -> tuple[int, int]:
    """The interval in epoch seconds, or ValueError when it cannot be real."""
    start_s, end_s = int(start.timestamp()), int(end.timestamp())
    if not 0 <= start_s < end_s or end_s - start_s > _MAX_INTERVAL_S:
        raise ValueError("bad interval")
    if end_s > now.timestamp() + _MAX_AHEAD_S:
        raise ValueError("interval is in the future")
    return start_s, end_s


def _record_id(item: Mapping[str, Any]) -> Optional[str]:
    metadata = item.get("metadata")
    record_id = metadata.get("id") if isinstance(metadata, dict) else None
    return _text(record_id) if record_id else None


def _steps(
    item: Mapping[str, Any], zone: Optional[tzinfo], now: datetime
) -> HealthSample:
    if "date" in item:
        day = date.fromisoformat(item["date"])
        start = datetime.combine(day, time(), zone)
        end = datetime.combine(day + timedelta(days=1), time(), zone)
    else:
        start, end = _instant(item["start_time"]), _instant(item["end_time"])
        day = start.astimezone(zone).date()
    start_s, end_s = _interval(start, end, now)
    count = int(item["count"])
    if not 0 < count <= IMPORT_MAX_STEPS:
        raise ValueError("bad step count")
    return HealthSample(
        kind="steps",
        date=day.isoformat(),
        start_s=start_s,
        end_s=end_s,
        value=count,
        record_id=_record_id(item),
    )


def _sleep(
    item: Mapping[str, Any], zone: Optional[tzinfo], now: datetime
) -> HealthSample:
    """One sleep session. The date is the day the user woke up."""
    end = _instant(item["session_end_time"])
    duration_s = int(item["duration_seconds"])
    start_s, end_s = _interval(end - timedelta(seconds=duration_s), end, now)
    awake_s = sum(
        int(stage["duration_seconds"])
        for stage in item.get("stages") or []
        if stage["stage"] in IMPORT_SLEEP_AWAKE_STAGES
    )
    minutes = round((duration_s - awake_s) / 60)
    if awake_s < 0 or minutes <= 0:
        raise ValueError("no sleep in the session")
    return HealthSample(
        kind="sleep",
        date=end.astimezone(zone).date().isoformat(),
        start_s=start_s,
        end_s=end_s,
        value=minutes,
        record_id=_record_id(item),
    )


def _workout(
    item: Mapping[str, Any], zone: Optional[tzinfo], now: datetime
) -> ImportedWorkout:
    start, end = _instant(item["start_time"]), _instant(item["end_time"])
    start_s, end_s = _interval(start, end, now)
    if end - start < timedelta(minutes=IMPORT_MIN_WORKOUT_MIN):
        raise ValueError("workout is too short")
    local = start.astimezone(zone)
    return ImportedWorkout(
        source_key=_record_id(item) or f"start:{start_s}",
        date=local.date().isoformat(),
        time=local.strftime("%H:%M"),
        start_s=start_s,
        end_s=end_s,
        exercise_type=IMPORT_EXERCISE_TYPES.get(str(item.get("type")), "other"),
        duration_min=round((end_s - start_s) / 60),
    )
