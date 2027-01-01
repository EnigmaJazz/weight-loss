"""The weather of the sky: the service's answers, the memory and the endpoints."""

import logging

import httpx
import pytest

from constants import WEATHER_KEEP_S, WEATHER_MAX_PLACES, WEATHER_RETRY_S
from models import Town, Weather
from weather import WeatherDesk, WeatherError, fetch_weather, find_towns, read_towns, read_weather

RAIN = Weather(sky="rain", wind_kmh=16)
KINVER = {"name": "Kinver", "lat": 52.4487, "lon": -2.2283}


class Service:
    """Stands in for Open-Meteo and keeps the places that it was asked for."""

    def __init__(self) -> None:
        self.asked: list[tuple[float, float]] = []
        self.fails = False

    async def __call__(self, lat: float, lon: float) -> Weather:
        self.asked.append((lat, lon))
        if self.fails:
            raise WeatherError("status 500")
        return RAIN


@pytest.fixture
def service(app) -> Service:
    service = Service()
    app.state.weather = WeatherDesk(service)
    return service


@pytest.mark.parametrize(("code", "sky"), [
    (0, "clear"), (2, "partly"), (3, "cloudy"), (45, "fog"), (63, "rain"), (75, "snow"), (95, "thunder"), (42, "partly"),
])
def test_a_weather_code_is_a_sky(code, sky):
    answer = {"current": {"weather_code": code, "wind_speed_10m": 15.8}}
    assert read_weather(answer) == Weather(sky=sky, wind_kmh=16)


@pytest.mark.parametrize("answer", [
    None, [], {}, {"current": None}, {"current": {"weather_code": 1}},
    {"current": {"weather_code": "1", "wind_speed_10m": 2}},
    {"current": {"weather_code": 1, "wind_speed_10m": float("nan")}},
])
def test_a_bad_weather_answer_is_refused(answer):
    with pytest.raises(WeatherError):
        read_weather(answer)


def test_towns_keep_the_area_and_a_rough_place():
    good = {"name": "Newport", "latitude": 51.58774, "longitude": -2.99835, "country": "United Kingdom", "admin1": "Wales", "admin2": "Newport"}
    assert read_towns({"results": [good, {"name": "No place"}, None]}) == [
        Town(name="Newport", area="Wales, United Kingdom", lat=51.6, lon=-3.0),
    ]
    assert read_towns({"generationtime_ms": 1}) == []  # no match
    with pytest.raises(WeatherError):
        read_towns({"results": "x"})


@pytest.mark.asyncio
async def test_neighbours_share_one_request_for_an_hour():
    service = Service()
    desk = WeatherDesk(service)
    assert await desk.at(52.4487, -2.2283, 0) == RAIN
    assert await desk.at(52.41, -2.19, WEATHER_KEEP_S - 1) == RAIN
    assert service.asked == [(52.4, -2.2)]
    await desk.at(52.4, -2.2, WEATHER_KEEP_S)
    assert len(service.asked) == 2


@pytest.mark.asyncio
async def test_a_fault_waits_before_the_next_try():
    service = Service()
    service.fails = True
    desk = WeatherDesk(service)
    assert await desk.at(1, 1, 0) is None
    assert await desk.at(1, 1, WEATHER_RETRY_S - 1) is None
    assert len(service.asked) == 1
    service.fails = False
    assert await desk.at(1, 1, WEATHER_RETRY_S) == RAIN


@pytest.mark.asyncio
async def test_the_memory_has_a_limit():
    service = Service()
    desk = WeatherDesk(service)
    for lat in range(WEATHER_MAX_PLACES + 1):
        await desk.at(lat / 10, 0, 0)
    await desk.at(0, 0, 0)  # the oldest place was forgotten
    assert len(service.asked) == WEATHER_MAX_PLACES + 2


@pytest.mark.asyncio
async def test_without_a_place_nothing_is_asked(auth_client, service):
    assert (await auth_client.get("/api/sky")).json() == {"place": None, "weather": None}
    assert service.asked == []


@pytest.mark.asyncio
async def test_a_town_is_saved_roughly_and_can_be_removed(auth_client, service):
    saved = {"place": {"name": "Kinver", "lat": 52.4, "lon": -2.2}, "weather": {"sky": "rain", "wind_kmh": 16}}
    assert (await auth_client.put("/api/sky/place", json=KINVER)).json() == saved
    assert (await auth_client.get("/api/sky")).json() == saved
    assert service.asked == [(52.4, -2.2)]
    assert (await auth_client.delete("/api/sky/place")).json() == {"place": None, "weather": None}
    assert (await auth_client.get("/api/sky")).json()["place"] is None


@pytest.mark.asyncio
async def test_a_place_on_the_equator_is_a_place(auth_client, service):
    await auth_client.put("/api/sky/place", json={"name": "Null Island", "lat": 0, "lon": 0})
    assert (await auth_client.get("/api/sky")).json()["place"] == {"name": "Null Island", "lat": 0, "lon": 0}


@pytest.mark.asyncio
async def test_the_location_of_the_phone_is_not_saved(auth_client, service):
    reply = (await auth_client.post("/api/sky/here", json={"lat": 48.8566, "lon": 2.3522})).json()
    assert reply == {"place": {"name": None, "lat": 48.9, "lon": 2.4}, "weather": {"sky": "rain", "wind_kmh": 16}}
    assert (await auth_client.get("/api/sky")).json()["place"] is None


@pytest.mark.asyncio
async def test_the_sky_works_without_the_service(auth_client, service):
    service.fails = True
    reply = await auth_client.put("/api/sky/place", json=KINVER)
    assert reply.status_code == 200
    assert reply.json()["weather"] is None and reply.json()["place"]["name"] == "Kinver"


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"lat": 91}, {"lon": -181}, {"name": ""}, {"name": "x" * 81}, {"lat": None}, {"more": 1}])
async def test_a_bad_place_is_refused(auth_client, service, change):
    assert (await auth_client.put("/api/sky/place", json=KINVER | change)).status_code == 422
    assert service.asked == []


@pytest.mark.asyncio
async def test_the_town_search(auth_client, app, monkeypatch):
    async def find(name: str) -> list[Town]:
        if name == "broken":
            raise WeatherError("status 500")
        return [Town(name=name, area="Staffordshire", lat=52.4, lon=-2.2)]

    monkeypatch.setattr("weather.find_towns", find)
    reply = await auth_client.post("/api/sky/towns", json={"name": " Kinver "})
    assert reply.json() == {"towns": [{"name": "Kinver", "area": "Staffordshire", "lat": 52.4, "lon": -2.2}]}
    assert (await auth_client.post("/api/sky/towns", json={"name": "broken"})).status_code == 503
    assert (await auth_client.post("/api/sky/towns", json={"name": "x"})).status_code == 422


@pytest.mark.asyncio
async def test_the_sky_needs_a_session(client):
    assert (await client.get("/api/sky")).status_code == 401
    assert (await client.post("/api/sky/towns", json={"name": "Kinver"})).status_code == 401
    assert (await client.put("/api/sky/place", json=KINVER)).status_code == 401
    assert (await client.post("/api/sky/here", json={"lat": 1, "lon": 1})).status_code == 401
    assert (await client.delete("/api/sky/place")).status_code == 401


@pytest.mark.asyncio
async def test_the_log_never_holds_a_place(monkeypatch, caplog):
    client = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"current": {"weather_code": 0, "wind_speed_10m": 1}})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **_: client(transport=httpx.MockTransport(answer)))
    with caplog.at_level(logging.INFO):
        assert (await fetch_weather(52.4, -2.2)).sky == "clear"
        assert await find_towns("Kinver") == []
    assert "52.4" not in caplog.text and "Kinver" not in caplog.text
