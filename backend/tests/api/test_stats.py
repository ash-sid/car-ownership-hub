from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from carhub.api.routers import stats


@pytest.fixture(autouse=True)
def _fresh_cache() -> Iterator[None]:
    stats.reset_cache()
    yield
    stats.reset_cache()


def test_stats_counts_are_numbers_and_need_no_login(client: TestClient) -> None:
    response = client.get("/stats")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"recalls", "complaints"}
    assert body["recalls"] >= 0
    assert body["complaints"] >= 0


def test_stats_answer_is_kept_between_calls(client: TestClient) -> None:
    first = client.get("/stats").json()
    assert stats._cached is not None
    assert client.get("/stats").json() == first
