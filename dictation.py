"""Speech to text with the voxtype program on this computer.

The phone sends plain samples and this module writes the WAV header, so no
program reads a sound file that a user made. It never logs what the user said."""

import asyncio
import os
import tempfile
import wave
from contextlib import suppress

from constants import DICTATION_SAMPLE_RATE


class DictationError(Exception):
    """The program gave no text. The message never holds the words of the user."""


def _write_wav(path: str, samples: bytes) -> None:
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(DICTATION_SAMPLE_RATE)
        wav.writeframes(samples)


def read_output(output: str) -> str:
    """The words in the output of the program: all that follows the first empty
    line. "" when it heard no speech."""
    _, _, text = output.partition("\n\n")
    return " ".join(text.split())


async def transcribe(program: str, samples: bytes) -> str:
    """The words in ``samples`` (16-bit, one channel). The caller sets the time
    limit; the program stops and the sound file goes in every case."""
    with tempfile.TemporaryDirectory(prefix="dictation-") as folder:
        path = os.path.join(folder, "speech.wav")
        await asyncio.to_thread(_write_wav, path, samples)
        try:
            process = await asyncio.create_subprocess_exec(
                program, "--history=false", "transcribe", path,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as exc:
            raise DictationError(type(exc).__name__) from exc
        try:
            output, _ = await process.communicate()
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
    if process.returncode:
        raise DictationError(f"exit status {process.returncode}")
    return read_output(output.decode("utf-8", "replace"))
