"""A small Redis wrapper for caching and counters.

Redis is an optimisation here, never a dependency: every method catches Redis errors and
returns an "unreachable" value (``None``, ``0`` or ``False``), so a dead Redis makes the
API slower, not broken. Short socket timeouts keep a dead Redis from stalling requests.
"""

import json
import logging
from functools import lru_cache
from typing import Any

import redis

from carhub.config import get_settings

log = logging.getLogger(__name__)

_VERSION_KEY = "cache:version"
_SOCKET_TIMEOUT_SECONDS = 0.25


class Cache:
    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(
            url,
            socket_connect_timeout=_SOCKET_TIMEOUT_SECONDS,
            socket_timeout=_SOCKET_TIMEOUT_SECONDS,
        )

    def get_json(self, key: str) -> Any | None:
        try:
            raw = self._client.get(key)
        except redis.RedisError:
            log.warning("Redis unavailable (get %s)", key)
            return None
        return None if raw is None else json.loads(raw)

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            self._client.set(key, json.dumps(value), ex=ttl_seconds)
        except redis.RedisError:
            log.warning("Redis unavailable (set %s)", key)

    def version(self) -> int:
        """Counter that is part of every cached lookup's key; see ``bump_version``."""
        try:
            raw = self._client.get(_VERSION_KEY)
        except redis.RedisError:
            return 0
        return int(raw) if raw else 0

    def bump_version(self) -> None:
        """Make every cached lookup unreachable (its key embeds the old version)."""
        try:
            self._client.incr(_VERSION_KEY)
        except redis.RedisError:
            log.warning("Redis unavailable (bump version)")

    def incr_window(self, key: str, window_seconds: int) -> int | None:
        """Add one to the counter at ``key`` and return it, or ``None`` if Redis is down.

        The counter expires ``window_seconds`` after its latest increment. Callers put the
        window in the key, so a late expiry only keeps a finished window's key a little
        longer. (``EXPIRE ... NX`` would be exact but needs Redis 7; without it a Redis 6
        server rejected the command and every limit silently switched off.)
        """
        try:
            pipe = self._client.pipeline()
            pipe.incr(key)
            pipe.expire(key, window_seconds)
            count = pipe.execute()[0]
        except redis.RedisError:
            return None
        return int(count)

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except redis.RedisError:
            return False


@lru_cache
def get_cache() -> Cache:
    return Cache(get_settings().redis_url)
