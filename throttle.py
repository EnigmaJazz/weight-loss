"""Pure attempt limiter for the login page — no I/O; the caller passes the time.

After ``free`` attempts a key must wait, and each further attempt doubles the
wait up to THROTTLE_MAX_WAIT_S. An attempt counts before its result is known,
so parallel requests cannot pass the limit together; a success takes it back.
The state is in memory: a restart clears it.
"""

from ipaddress import IPv6Address, ip_address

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


class Throttle:
    def __init__(self, free: int) -> None:
        self._free = free
        self._attempts: dict[str, Attempts] = {}

    def take(self, key: str, now: float) -> int:
        """Count one attempt and return 0, or return the seconds left to wait.
        A refused attempt does not count, so it never makes the wait longer."""
        entry = self._attempts.get(key)
        if entry is None or now - entry.last >= THROTTLE_FORGET_S:
            entry = Attempts(count=0, last=now)
        over = entry.count - self._free
        if over >= 0:
            # The exponent is capped too: a huge power is slow to compute.
            wait = min(THROTTLE_FIRST_WAIT_S * 2 ** min(over, 16), THROTTLE_MAX_WAIT_S)
            left = entry.last + wait - now
            if left > 0:
                return int(left) + 1
        if key not in self._attempts and len(self._attempts) >= THROTTLE_MAX_KEYS:
            self._drop_oldest()
        self._attempts[key] = Attempts(count=entry.count + 1, last=now)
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
