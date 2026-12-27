"""Recipe photos that the server reads in the background, with a fake model."""

import asyncio
import base64
import logging
from datetime import date
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import ai_client
import recipe_jobs
from constants import PHOTO_REQUESTS_PER_HOUR, RECIPE_PHOTO_MAX_BYTES
from messages import RECIPE_MESSAGES
from recipe_jobs import RecipeJobs
from tests.conftest import DEFAULT_PASSWORD
from tests.test_nl_log import FAKE_URL
from tests.test_recipe import _answer, jpeg

Pair = tuple[httpx.AsyncClient, httpx.AsyncClient]
URL = "/api/recipe/read"
TODAY = date.today().isoformat()


class FakeReader:
    """Stands in for ai_client.complete. It waits while ``go`` is not set."""

    def __init__(self) -> None:
        self.content = _answer()
        self.photos: list[bytes] = []
        self.go = asyncio.Event()
        self.go.set()

    async def __call__(self, url: str, body: dict[str, Any]) -> str:
        (part,) = body["messages"][1]["content"]
        head, _, data = part["image_url"]["url"].partition(",")
        assert (url, head) == (FAKE_URL, "data:image/jpeg;base64")
        self.photos.append(base64.b64decode(data))
        await self.go.wait()
        return self.content


@pytest.fixture
def reader(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> FakeReader:
    app.state.ai_url = FAKE_URL
    fake = FakeReader()
    monkeypatch.setattr(ai_client, "complete", fake)
    return fake


async def _send(client: httpx.AsyncClient, photo: bytes = jpeg(), **query: str) -> httpx.Response:
    return await client.post(
        URL, content=photo, params={"date": TODAY, **query}, headers={"Content-Type": "image/jpeg"}
    )


async def _job(client: httpx.AsyncClient) -> Any:
    return (await client.get(URL)).json()["job"]


async def _result(client: httpx.AsyncClient) -> Any:
    async with asyncio.timeout(5):
        while (job := await _job(client))["state"] == "reading":
            await asyncio.sleep(0.01)
    return job


@pytest.mark.asyncio
async def test_the_user_does_not_wait_and_nothing_is_stored(
    auth_client: httpx.AsyncClient, reader: FakeReader
) -> None:
    assert await _job(auth_client) is None
    reader.go.clear()
    resp = await _send(auth_client, time="18:30")
    assert resp.status_code == 202
    job = resp.json()["job"]
    assert (job["state"], job["date"], job["time"]) == ("reading", TODAY, "18:30")
    assert await _job(auth_client) == job
    reader.go.set()
    done = await _result(auth_client)
    assert (done["id"], done["state"], done["time"]) == (job["id"], "ready", "18:30")
    found = done["recipe"]
    assert (found["title"], found["servings"], found["read_twice"]) == ("Chilli", 4, False)
    assert [(i["text"], i["ask"], i["food"]["kcal"]) for i in found["ingredients"]] == [
        ("beef mince", False, 870), ("oil", False, 135),
    ]
    assert reader.photos == [jpeg()]
    assert (await auth_client.get("/api/meals")).json()["entries"] == []
    assert (await auth_client.delete(f"{URL}/other")).json() == {"deleted": False}
    assert (await auth_client.delete(f"{URL}/{job['id']}")).json() == {"deleted": True}
    assert await _job(auth_client) is None


@pytest.mark.asyncio
async def test_a_user_sees_and_stops_only_their_own_photo(pair: Pair, reader: FakeReader) -> None:
    alice, bob = pair
    job = (await _send(alice)).json()["job"]
    assert await _job(bob) is None
    assert (await bob.delete(f"{URL}/{job['id']}")).json() == {"deleted": False}
    assert (await _result(alice))["state"] == "ready"


@pytest.mark.asyncio
async def test_each_user_has_one_photo_and_the_others_wait(pair: Pair, reader: FakeReader) -> None:
    alice, bob = pair
    reader.go.clear()
    first = (await _send(alice)).json()["job"]
    assert (await _send(alice)).status_code == 409
    assert (await _send(bob)).status_code == 202
    await asyncio.sleep(0.05)
    assert len(reader.photos) == 1
    await alice.delete(f"{URL}/{first['id']}")  # a stopped photo lets the next one go
    reader.go.set()
    assert (await _result(bob))["state"] == "ready"
    assert await _job(alice) is None


@pytest.mark.asyncio
async def test_a_photo_needs_a_session_and_a_model(
    client: httpx.AsyncClient, reader: FakeReader
) -> None:
    assert (await _send(client)).status_code == 401
    assert (await client.get(URL)).status_code == 401
    assert (await client.delete(f"{URL}/x")).status_code == 401
    assert reader.photos == []


@pytest.mark.asyncio
async def test_recipe_photos_are_off_without_an_address(auth_client: httpx.AsyncClient) -> None:
    assert (await _send(auth_client)).status_code == 503


@pytest.mark.asyncio
async def test_a_bad_request_does_not_reach_the_model(
    auth_client: httpx.AsyncClient, reader: FakeReader
) -> None:
    assert (await _send(auth_client, b"GIF89a")).status_code == 422
    assert (await _send(auth_client, jpeg(9000, 9000))).status_code == 422
    assert (await _send(auth_client, date="yesterday")).status_code == 422
    assert (await _send(auth_client, time="6 pm")).status_code == 422
    big = jpeg() + bytes(RECIPE_PHOTO_MAX_BYTES)
    assert (await _send(auth_client, big)).status_code == 413
    assert reader.photos == [] and await _job(auth_client) is None


@pytest.mark.asyncio
async def test_a_bad_answer_fails_and_is_not_logged(
    auth_client: httpx.AsyncClient, reader: FakeReader, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    reader.content = "secret recipe"
    await _send(auth_client)
    job = await _result(auth_client)
    assert (job["state"], job["recipe"]) == ("failed", None)
    assert "could not be read" in caplog.text and "secret" not in caplog.text
    reader.content = _answer(ingredients=[])
    assert (await _send(auth_client)).status_code == 202
    assert (await _result(auth_client))["state"] == "nothing"


@pytest.mark.asyncio
async def test_photos_have_a_limit_for_each_user(pair: Pair, reader: FakeReader) -> None:
    alice, bob = pair
    for _ in range(PHOTO_REQUESTS_PER_HOUR):
        assert (await _send(alice)).status_code == 202
        await _result(alice)
    assert (await _send(alice)).status_code == 429
    assert (await _send(bob)).status_code == 202


async def _subscribe(client: httpx.AsyncClient) -> None:
    resp = await client.post("/api/push/subscribe", json={
        "endpoint": "https://push.example/1", "p256dh": "k", "auth": "a",
    })
    assert resp.status_code in (200, 201), resp.text


@pytest.mark.asyncio
async def test_a_closed_app_gets_a_notification_without_the_dish(
    app: FastAPI, auth_client: httpx.AsyncClient, reader: FakeReader,
    stub_push: list[dict[str, str]], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recipe_jobs, "RECIPE_NOTICE_WAIT_S", 0.2)
    await _subscribe(auth_client)
    await _send(auth_client)
    job = await _result(auth_client)
    seen = await auth_client.post(f"{URL}/{job['id']}/seen")  # the open app showed it
    assert seen.json() == {"seen": True}
    assert (await auth_client.post(f"{URL}/other/seen")).json() == {"seen": False}
    await asyncio.sleep(0.4)
    assert stub_push == []
    for content, state in ((_answer(), "ready"), (_answer(ingredients=[]), "nothing"), ("x", "failed")):
        reader.content = content
        await _send(auth_client)
        await _result(auth_client)  # an answer that the app possibly never showed
        await asyncio.sleep(0.4)
        title, body = RECIPE_MESSAGES[state]
        last = stub_push.pop()
        assert (last["title"], last["body"]) == (title, body)
    assert stub_push == []


@pytest.mark.asyncio
async def test_a_result_is_forgotten_after_a_day(
    app: FastAPI, auth_client: httpx.AsyncClient, reader: FakeReader,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recipe_jobs, "RECIPE_KEEP_S", 0.2)
    await _send(auth_client)
    await _result(auth_client)
    assert await _job(auth_client) is not None
    await asyncio.sleep(0.3)
    assert app.state.recipe_jobs._jobs == {}  # also if nobody asks again


@pytest.mark.asyncio
async def test_a_deleted_account_and_a_stopped_server_end_the_work(
    app: FastAPI, pair: Pair, reader: FakeReader
) -> None:
    alice, bob = pair
    jobs: RecipeJobs = app.state.recipe_jobs
    reader.go.clear()
    await _send(alice)
    await _send(bob)
    resp = await alice.post("/api/auth/delete-account", json={"password": DEFAULT_PASSWORD})
    assert resp.status_code == 200 and len(jobs._jobs) == 1
    await jobs.close()
    assert jobs._jobs == {} and jobs._tasks == {}
