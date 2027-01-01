"""The weather for the sky of the scenes, from Open-Meteo.

The service gets one approximate location (one decimal, about 10 km) or the name
of a town, never a user. This module never logs a location or a name."""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable
from typing import Any, Optional

import httpx

from constants import WEATHER_KEEP_S, WEATHER_MAX_PLACES, WEATHER_RETRY_S, WEATHER_TIMEOUT_S
from models import Town, Weather

# httpx logs each URL, and here the URL holds the place.
logging.getLogger("httpx").setLevel(logging.WARNING)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TOWN_URL = "https://geocoding-api.open-meteo.com/v1/search"

# The WMO weather codes of the service, as the skies that the app can draw.
SKIES = {
    0: "clear", 1: "clear", 2: "partly", 3: "cloudy", 45: "fog", 48: "fog",
    **dict.fromkeys((51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82), "rain"),
    **dict.fromkeys((71, 73, 75, 77, 85, 86), "snow"),
    **dict.fromkeys((95, 96, 99), "thunder"),
}


class WeatherError(Exception):
    """The service gave no usable answer. The message never holds a place."""


def rough(degrees: float) -> float:
    """A coordinate that is good enough for the weather and hides the address."""
    return round(degrees, 1) + 0.0  # no "-0.0"


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise WeatherError("no number")
    return float(value)


def read_weather(answer: Any) -> Weather:
    """The answer of the forecast service as a sky."""
    try:
        current = answer["current"]
        code, wind = current["weather_code"], current["wind_speed_10m"]
    except (LookupError, TypeError) as exc:
        raise WeatherError("no weather") from exc
    return Weather(sky=SKIES.get(int(_number(code)), "partly"), wind_kmh=round(_number(wind)))


def read_towns(answer: Any) -> list[Town]:
    """The towns in the answer of the search; a row with a fault is left out."""
    rows = answer.get("results", []) if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        raise WeatherError("no towns")
    towns = []
    for row in rows:
        try:
            name, lat, lon = row["name"], _number(row["latitude"]), _number(row["longitude"])
        except (LookupError, TypeError, WeatherError):
            continue
        if not isinstance(name, str) or not name:
            continue
        area = [row.get(key) for key in ("admin2", "admin1", "country")]
        parts = [part for part in area if isinstance(part, str) and part and part != name]
        towns.append(Town(name=name[:80], area=", ".join(dict.fromkeys(parts))[:160], lat=rough(lat), lon=rough(lon)))
    return towns


async def _get(url: str, params: dict[str, str | int | float]) -> Any:
    try:
        async with asyncio.timeout(WEATHER_TIMEOUT_S):
            async with httpx.AsyncClient(trust_env=False, timeout=None) as client:
                reply = await client.get(url, params=params)
        if reply.status_code != 200:
            raise WeatherError(f"status {reply.status_code}")
        return reply.json()
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError) as exc:
        raise WeatherError(type(exc).__name__) from exc


async def fetch_weather(lat: float, lon: float) -> Weather:
    return read_weather(await _get(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "current": "weather_code,wind_speed_10m",
    }))


async def find_towns(name: str) -> list[Town]:
    return read_towns(await _get(TOWN_URL, {"name": name, "count": 5, "language": "en", "format": "json"}))


class WeatherDesk:
    """The last weather of each place, in memory. Users near each other share
    one request, and a fault of the service waits before the next try."""

    def __init__(self, fetch: Callable[[float, float], Awaitable[Weather]] = fetch_weather) -> None:
        self._fetch = fetch
        self._known: dict[tuple[float, float], tuple[float, Optional[Weather]]] = {}
        self._lock = asyncio.Lock()

    async def at(self, lat: float, lon: float, now: float) -> Optional[Weather]:
        """The weather at a place, or None when the service does not answer."""
        place = (rough(lat), rough(lon))
        async with self._lock:
            until, weather = self._known.get(place, (now, None))
            if now < until:
                return weather
            try:
                weather, keep_s = await self._fetch(*place), WEATHER_KEEP_S
            except WeatherError:
                weather, keep_s = None, WEATHER_RETRY_S
            self._known = {key: row for key, row in self._known.items() if now < row[0]}
            while len(self._known) >= WEATHER_MAX_PLACES:
                del self._known[next(iter(self._known))]
            self._known[place] = (now + keep_s, weather)
            return weather
