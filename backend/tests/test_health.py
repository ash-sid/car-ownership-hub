from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from carhub.api.main import create_app
from carhub.db import get_session


def test_health_reports_ok_when_database_reachable(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


class _BrokenSession:
    def execute(self, *_args: object, **_kwargs: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_health_returns_503_when_database_unreachable() -> None:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: _BrokenSession()
    with TestClient(app) as c:
        response = c.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable"}
