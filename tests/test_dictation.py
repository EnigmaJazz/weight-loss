"""Dictation: the output of the program, the call to it, and the endpoint."""

import asyncio
import logging
import os
import wave
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

import dictation
from constants import DICTATION_MAX_BYTES, DICTATION_REQUESTS_PER_HOUR

Pair = tuple[httpx.AsyncClient, httpx.AsyncClient]
SAMPLES = b"\x01\x02" * 1600
HEADER = 'Loading audio file: "x"\\nAudio format: 16000 Hz\\nProcessing 1 samples...\\n\\n'


def _program(folder: Path, script: str) -> str:
    """A stand-in for voxtype. It keeps a copy of the sound file and its path."""
    path = folder / "voxtype"
    path.write_text(
        f'#!/bin/sh\ncp "$3" "{folder}/heard.wav"\nprintf "%s" "$*" > "{folder}/args"\n{script}\n'
    )
    path.chmod(0o755)
    return str(path)


def _sound_folder(folder: Path) -> str:
    return os.path.dirname((folder / "args").read_text().split()[-1])


# ---- the program -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("output", "text"),
    [
        ("Loading\nProcessing\n\nTwo eggs.\n", "Two eggs."),
        ("Loading\n\nTwo eggs\n\nand toast.\n", "Two eggs and toast."),
        ("Loading\n\n\n", ""),
        ("Loading audio file", ""),
        ("", ""),
    ],
)
def test_the_words_come_after_the_first_empty_line(output: str, text: str) -> None:
    assert dictation.read_output(output) == text


@pytest.mark.asyncio
async def test_the_program_gets_a_wav_file_that_goes_afterwards(tmp_path: Path) -> None:
    program = _program(tmp_path, f"printf '{HEADER}Two eggs.\\n'")
    assert await dictation.transcribe(program, SAMPLES) == "Two eggs."
    with wave.open(str(tmp_path / "heard.wav")) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
        assert wav.readframes(5000) == SAMPLES
    assert (tmp_path / "args").read_text().startswith("--history=false transcribe ")
    assert not os.path.exists(_sound_folder(tmp_path))


@pytest.mark.asyncio
async def test_a_program_that_fails_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(dictation.DictationError):
        await dictation.transcribe(_program(tmp_path, "exit 3"), SAMPLES)
    with pytest.raises(dictation.DictationError):
        await dictation.transcribe(str(tmp_path / "missing"), SAMPLES)


@pytest.mark.asyncio
async def test_a_slow_program_is_stopped(tmp_path: Path) -> None:
    program = _program(tmp_path, f'echo $$ > "{tmp_path}/pid"\nexec sleep 30')
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.5):
            await dictation.transcribe(program, SAMPLES)
    pid = int((tmp_path / "pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert not os.path.exists(_sound_folder(tmp_path))


# ---- endpoint ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_speech_becomes_text_and_is_not_logged(
    app: FastAPI, auth_client: httpx.AsyncClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app.state.dictation_program = _program(tmp_path, f"printf '{HEADER}Two secret eggs.\\n'")
    resp = await auth_client.post("/api/dictate", content=SAMPLES)
    assert (resp.status_code, resp.json()) == (200, {"text": "Two secret eggs."})
    app.state.dictation_program = _program(tmp_path, "echo secret; exit 1")
    assert (await auth_client.post("/api/dictate", content=SAMPLES)).status_code == 503
    assert "dictation failed" in caplog.text and "secret" not in caplog.text


@pytest.mark.asyncio
async def test_dictation_needs_a_session_and_a_program(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.state.dictation_program = "/bin/false"
    assert (await client.post("/api/dictate", content=SAMPLES)).status_code == 401


@pytest.mark.asyncio
async def test_dictation_is_off_without_a_program(
    app: FastAPI, auth_client: httpx.AsyncClient
) -> None:
    assert (await auth_client.post("/api/dictate", content=SAMPLES)).status_code == 503
    assert (await auth_client.get("/api/log/parse")).json()["dictation"] is False
    app.state.dictation_program = "/bin/false"
    assert (await auth_client.get("/api/log/parse")).json()["dictation"] is True


@pytest.mark.asyncio
async def test_a_bad_recording_does_not_reach_the_program(
    app: FastAPI, auth_client: httpx.AsyncClient, tmp_path: Path
) -> None:
    app.state.dictation_program = _program(tmp_path, "exit 0")
    for body, status in ((b"", 422), (b"abc", 422), (bytes(DICTATION_MAX_BYTES + 2), 413)):
        assert (await auth_client.post("/api/dictate", content=body)).status_code == status
    assert not (tmp_path / "args").exists()


@pytest.mark.asyncio
async def test_dictation_has_a_limit_for_each_user(
    app: FastAPI, pair: Pair, tmp_path: Path
) -> None:
    alice, bob = pair
    app.state.dictation_program = _program(tmp_path, f"printf '{HEADER}Hi.\\n'")
    for _ in range(DICTATION_REQUESTS_PER_HOUR):
        assert (await alice.post("/api/dictate", content=SAMPLES)).status_code == 200
    assert (await alice.post("/api/dictate", content=SAMPLES)).status_code == 429
    assert (await bob.post("/api/dictate", content=SAMPLES)).status_code == 200
