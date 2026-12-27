"""The one HTTP call to the language model (an OpenAI-compatible server).

The address comes from WEIGHT_LOSS_AI_URL. The body holds health text, so this
module never logs it, never follows a redirect and never uses a proxy."""

import asyncio
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlparse

import httpx


class ModelError(Exception):
    """The model gave no usable reply. The message never holds user text."""


def is_local(url: str) -> bool:
    """True when ``url`` points to this computer."""
    try:
        host = urlparse(url).hostname or ""
        return host == "localhost" or ip_address(host).is_loopback
    except ValueError:  # no address, or a name
        return False


async def ask(url: str, lock: asyncio.Lock, body: dict[str, Any], limit_s: float) -> str:
    """The model's answer. One request at a time: other programs share the
    model. The time limit includes the wait for the lock."""
    async with asyncio.timeout(limit_s), lock:
        return await complete(url, body)


async def complete(url: str, body: dict[str, Any]) -> str:
    """Send one chat request and return the text of the answer. The caller sets
    the time limit."""
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=None) as client:
            reply = await client.post(f"{url}/chat/completions", json=body)
        if reply.status_code != 200:
            raise ModelError(f"status {reply.status_code}")
        content = reply.json()["choices"][0]["message"]["content"]
    except (
        httpx.HTTPError, httpx.InvalidURL, ValueError, LookupError, TypeError,
        RecursionError,
    ) as exc:
        raise ModelError(type(exc).__name__) from exc
    if not isinstance(content, str):
        raise ModelError("no text")
    return content
