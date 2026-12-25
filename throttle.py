"""Pure request limiters — no I/O; the caller passes the time.

``RateLimit`` allows a number of requests in a moving window. ``Throttle`` is
the attempt limiter for the login page.

After ``free`` attempts a key must wait, and each further attempt doubles the
wait up to THROTTLE_MAX_WAIT_S. An attempt counts before its result is known,
so parallel requests cannot pass the limit together; a success takes it back.
The state is in memory: a restart clears it.
"""

from hashlib import sha256
from ipaddress import IPv6Address, ip_address
from math import ceil

from constants import (
    THROTTLE_FIRST_WAIT_S,
    THROTTLE_FORGET_S,
    THROTTLE_MAX_KEYS,
    THROTTLE_MAX_WAIT_S,
)
from models import Attempts


def address_key(host: str) -> str:
    """The limiter key of a client address. One IPv6 network is one client,
    because a single device can use every address in it."""
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address):
        return f"{address.exploded[:19]}::/64"
    return str(address)


def account_key(kind: str, name: str) -> str:
    """The limiter key of an account name. The digest keeps every key short,
    because a stranger can send a name of any length."""
    return f"{kind}:{sha256(name.encode()).hexdigest()}"


class RateLimit:
    """At most ``most`` requests per user in any ``window_s`` seconds. The state
    is in memory and holds one short list for each user."""

    def __init__(self, most: int, window_s: float) -> None:
        self._most = most
        self._window_s = window_s
        self._times: dict[int, list[float]] = {}

    def take(self, user_id: int, now: float) -> int:
        """Count one request and return 0, or return the seconds left to wait.
        A refused request does not count."""
        times = [t for t in self._times.get(user_id, []) if now - t < self._window_s]
        self._times[user_id] = times
        if len(times) >= self._most:
            return ceil(times[0] + self._window_s - now)
        times.append(now)
        return 0


class Throttle:
    def __init__(self, free: int) -> None:
        self._free = free
        self._attempts: dict[str, Attempts] = {}

    def wait(self, key: str, now: float) -> int:
        """The seconds left to wait, or 0. This does not count an attempt."""
        entry = self._attempts.get(key)
        if entry is None or now - entry.last >= THROTTLE_FORGET_S:
            return 0
        over = entry.count - self._free
        if over < 0:
            return 0
        # The exponent is capped too: a huge power is slow to compute.
        wait = min(THROTTLE_FIRST_WAIT_S * 2 ** min(over, 16), THROTTLE_MAX_WAIT_S)
        left = entry.last + wait - now
        return int(left) + 1 if left > 0 else 0

    def take(self, key: str, now: float) -> int:
        """Count one attempt and return 0, or return the seconds left to wait.
        A refused attempt does not count, so it never makes the wait longer."""
        left = self.wait(key, now)
        if left > 0:
            return left
        entry = self._attempts.get(key)
        if entry is None and len(self._attempts) >= THROTTLE_MAX_KEYS:
            self._drop_oldest()
        if entry is None or now - entry.last >= THROTTLE_FORGET_S:
            count = 0
        else:
            count = entry.count
        self._attempts[key] = Attempts(count=count + 1, last=now)
        return 0

    def give_back(self, key: str) -> None:
        """Take back one attempt that succeeded."""
        entry = self._attempts.get(key)
        if entry is not None:
            entry.count = max(0, entry.count - 1)

    def clear(self, key: str) -> None:
        self._attempts.pop(key, None)

    def _drop_oldest(self) -> None:
        """Free a tenth of the keys, so that a flood cannot fill the memory."""
        oldest = sorted(self._attempts, key=lambda key: self._attempts[key].last)
        for key in oldest[: max(1, THROTTLE_MAX_KEYS // 10)]:
            del self._attempts[key]
