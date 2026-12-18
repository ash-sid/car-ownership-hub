"""The Redis wrapper: values round-trip, and a dead Redis never raises."""

import time

from carhub.cache import Cache, get_cache

DEAD_URL = "redis://localhost:1/0"


def test_json_round_trip() -> None:
    cache = get_cache()
    assert cache.get_json("k") is None
    cache.set_json("k", {"a": [1, 2], "b": None}, ttl_seconds=60)
    assert cache.get_json("k") == {"a": [1, 2], "b": None}


def test_ttl_expires() -> None:
    cache = get_cache()
    cache.set_json("k", 1, ttl_seconds=1)
    time.sleep(1.2)
    assert cache.get_json("k") is None


def test_bump_version_increments() -> None:
    cache = get_cache()
    before = cache.version()
    cache.bump_version()
    assert cache.version() == before + 1


def test_incr_window_counts_and_expires() -> None:
    cache = get_cache()
    assert cache.incr_window("w", 1) == 1
    assert cache.incr_window("w", 1) == 2
    time.sleep(1.2)
    assert cache.incr_window("w", 1) == 1


def test_unreachable_redis_never_raises() -> None:
    cache = Cache(DEAD_URL)
    cache.set_json("k", 1, ttl_seconds=60)
    assert cache.get_json("k") is None
    assert cache.version() == 0
    cache.bump_version()
    assert cache.incr_window("w", 60) is None
    assert cache.ping() is False
