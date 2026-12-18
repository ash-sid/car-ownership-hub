import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from carhub.api.main import create_app
from carhub.cache import get_cache
from carhub.config import get_settings
from carhub.db import get_session


def test_health_reports_ok_when_database_reachable(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "cache": "ok"}


class _BrokenSession:
    def execute(self, *_args: object, **_kwargs: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_health_returns_503_when_database_unreachable() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    with TestClient(app) as c:
        response = c.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable", "cache": "ok"}


def test_health_stays_200_when_redis_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    get_settings.cache_clear()
    get_cache.cache_clear()
    try:
        response = client.get("/health")
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        get_cache.cache_clear()
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "cache": "unavailable"}
