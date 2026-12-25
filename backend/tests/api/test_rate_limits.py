"""Rate limits: the limiter's behaviour on a tiny app, and its wiring on the real routes."""

from collections.abc import Iterator

import pytest
import redis
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from carhub.cache import Cache, get_cache
from carhub.config import get_settings
from carhub.ratelimit import AUTHENTICATED, LOGIN, LOOKUP, REGISTER, VIN, Rule, limit
from carhub.services import auth

TINY = Rule("tiny", requests=3, window_seconds=60)
TINY_LOCAL = Rule("tiny-local", requests=3, window_seconds=60, local_fallback=True)


def _tiny_app(rule: Rule) -> FastAPI:
    app = FastAPI()

    @app.get("/ping", dependencies=[Depends(limit(rule))])
    def ping() -> dict[str, str]:
        return {"ok": "yes"}

    return app


@pytest.fixture
def tiny() -> Iterator[TestClient]:
    with TestClient(_tiny_app(TINY)) as c:
        yield c


def _set_env(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    get_cache.cache_clear()


@pytest.fixture(autouse=True)
def _reset_settings() -> Iterator[None]:
    yield
    get_settings.cache_clear()
    get_cache.cache_clear()


def test_over_limit_returns_429_with_retry_after(tiny: TestClient) -> None:
    assert [tiny.get("/ping").status_code for _ in range(3)] == [200, 200, 200]

    blocked = tiny.get("/ping")

    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["Retry-After"]) <= 60
    assert blocked.json() == {"detail": "Too many requests. Try again later."}


def test_headers_report_limit_and_remaining(tiny: TestClient) -> None:
    first = tiny.get("/ping")
    second = tiny.get("/ping")

    assert first.headers["X-RateLimit-Limit"] == "3"
    assert first.headers["X-RateLimit-Remaining"] == "2"
    assert second.headers["X-RateLimit-Remaining"] == "1"


def test_trusted_header_separates_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, TRUSTED_PROXY_HEADER="CF-Connecting-IP")
    with TestClient(_tiny_app(TINY)) as client:
        for _ in range(3):
            assert client.get("/ping", headers={"CF-Connecting-IP": "1.1.1.1"}).status_code == 200
        assert client.get("/ping", headers={"CF-Connecting-IP": "1.1.1.1"}).status_code == 429
        assert client.get("/ping", headers={"CF-Connecting-IP": "2.2.2.2"}).status_code == 200


def test_spoofed_header_is_ignored_when_untrusted(tiny: TestClient) -> None:
    codes = [
        tiny.get(
            "/ping", headers={"CF-Connecting-IP": f"9.9.9.{i}", "X-Forwarded-For": f"8.8.8.{i}"}
        ).status_code
        for i in range(4)
    ]
    assert codes == [200, 200, 200, 429]


def test_authenticated_clients_are_counted_per_user() -> None:
    mine = {"Authorization": f"Bearer {auth.create_access_token(1).token}"}
    theirs = {"Authorization": f"Bearer {auth.create_access_token(2).token}"}
    with TestClient(_tiny_app(TINY)) as client:
        assert [client.get("/ping", headers=mine).status_code for _ in range(4)] == [
            200,
            200,
            200,
            429,
        ]
        assert client.get("/ping", headers=theirs).status_code == 200


def test_invalid_token_is_counted_by_ip(tiny: TestClient) -> None:
    bad = {"Authorization": "Bearer not-a-token"}
    assert [tiny.get("/ping", headers=bad).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert tiny.get("/ping").status_code == 429  # same IP, same counter


def test_fails_open_when_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, REDIS_URL="redis://localhost:1/0")
    with TestClient(_tiny_app(TINY)) as client:
        assert all(client.get("/ping").status_code == 200 for _ in range(10))


def test_local_fallback_still_limits_when_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, REDIS_URL="redis://localhost:1/0")
    with TestClient(_tiny_app(TINY_LOCAL)) as client:
        assert [client.get("/ping").status_code for _ in range(4)] == [200, 200, 200, 429]


def test_disabled_flag_turns_limits_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_env(monkeypatch, RATE_LIMIT_ENABLED="false")
    with TestClient(_tiny_app(TINY)) as client:
        responses = [client.get("/ping") for _ in range(10)]
    assert all(r.status_code == 200 for r in responses)
    assert "X-RateLimit-Limit" not in responses[0].headers


@pytest.mark.parametrize(
    ("method", "path", "rule"),
    [
        ("get", "/vehicles/lookup?make=Honda&model=Civic&year=2021", "lookup"),
        ("get", "/vehicles/vin/1HGCM82633A004352", "vin"),
        ("get", "/vehicles/vin/1HGCM82633A004352/recalls", "vin"),
        ("post", "/auth/token", "login"),
        ("post", "/auth/register", "register"),
        ("get", "/garage/vehicles", "authenticated"),
        ("get", "/garage/service-types", "authenticated"),
    ],
)
def test_real_routes_count_against_their_rule(
    client: TestClient, method: str, path: str, rule: str
) -> None:
    getattr(client, method)(path)  # most of these fail validation or auth; still counted

    keys = [k.decode() for k in redis.Redis.from_url(get_settings().redis_url).keys("rl:*")]
    assert [k for k in keys if k.startswith(f"rl:{rule}:ip:")]


def test_default_limits() -> None:
    assert [
        (r.requests, r.window_seconds) for r in (LOOKUP, VIN, LOGIN, REGISTER, AUTHENTICATED)
    ] == [
        (60, 60),
        (20, 60),
        (10, 60),
        (5, 3600),
        (120, 60),
    ]


def test_login_is_limited_per_ip(client: TestClient) -> None:
    codes = [
        client.post(
            "/auth/token", data={"username": "a@example.com", "password": "wrong-pass-1"}
        ).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


def test_health_is_not_limited(client: TestClient) -> None:
    assert "X-RateLimit-Limit" not in client.get("/health").headers


def test_sign_in_and_sign_up_ignore_the_bearer_token() -> None:
    by_ip = Rule("by-ip", requests=3, window_seconds=60, by_ip=True)
    tokens = [
        {"Authorization": f"Bearer {auth.create_access_token(i).token}"} for i in (1, 2, 3, 4)
    ]
    with TestClient(_tiny_app(by_ip)) as client:
        # Four different users, one address: the fourth is stopped.
        assert [client.get("/ping", headers=h).status_code for h in tokens] == [200, 200, 200, 429]


def test_error_responses_carry_the_rate_limit_headers(client: TestClient) -> None:
    unauthorized = client.get("/garage/vehicles")
    missing = client.get("/vehicles/lookup", params={"make": "Honda"})  # year is required

    assert unauthorized.status_code == 401
    assert unauthorized.headers["X-RateLimit-Limit"] == "120"
    assert missing.status_code == 422
    assert missing.headers["X-RateLimit-Limit"] == "60"


class _Redis6Pipeline:
    """A pipeline for a Redis that predates ``EXPIRE ... NX`` (it rejects the option)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def incr(self, key: str) -> None:
        self.calls.append("incr")

    def expire(self, key: str, seconds: int, **options: bool) -> None:
        if options:
            raise redis.ResponseError("syntax error")
        self.calls.append("expire")

    def execute(self) -> list[int]:
        return [1, 1]


def test_counter_works_on_a_redis_without_expire_nx() -> None:
    cache = Cache("redis://localhost:1/0")
    pipeline = _Redis6Pipeline()
    cache._client.pipeline = lambda: pipeline  # type: ignore[method-assign,assignment]

    assert cache.incr_window("rl:test", 60) == 1
    assert pipeline.calls == ["incr", "expire"]
