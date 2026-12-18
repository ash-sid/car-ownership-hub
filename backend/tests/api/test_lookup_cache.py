"""Lookups and VIN decodes are cached in Redis and refreshed when data changes."""

from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from carhub.cache import get_cache
from carhub.config import get_settings
from carhub.pipeline import tc_recalls
from carhub.services import spikes
from carhub.services.vin import VinDecoder
from tests.services.test_vin import VALID_VIN, vpic_result

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
CIVIC = {"make": "honda", "model": "civic", "year": 2021}


def _lookup(client: TestClient, **params: object) -> dict[str, object]:
    response = client.get("/vehicles/lookup", params=params or CIVIC)
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def _delete_recalls(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM recalls"))


@pytest.fixture
def loaded(engine: Engine) -> None:
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")


@pytest.mark.usefixtures("loaded")
def test_second_lookup_is_served_from_cache(client: TestClient, engine: Engine) -> None:
    first = _lookup(client)
    assert first["recalls"]

    _delete_recalls(engine)

    assert _lookup(client)["recalls"] == first["recalls"]


@pytest.mark.usefixtures("loaded")
def test_equivalent_names_share_one_entry_but_echo_the_request(
    client: TestClient, engine: Engine
) -> None:
    first = _lookup(client, make="Honda", model="Civic", year=2021)
    _delete_recalls(engine)

    second = _lookup(client, make="HONDA", model="civic", year=2021)

    assert second["recalls"] == first["recalls"]
    assert second["vehicle"]["make"] == "HONDA"  # type: ignore[index]


@pytest.mark.usefixtures("loaded")
def test_different_years_are_separate_entries(client: TestClient, engine: Engine) -> None:
    assert _lookup(client)["recalls"]
    _delete_recalls(engine)

    assert _lookup(client, make="honda", model="civic", year=2022)["recalls"] == []


def test_ingest_run_invalidates_cached_lookups(client: TestClient, engine: Engine) -> None:
    assert _lookup(client)["recalls"] == []

    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")

    assert _lookup(client)["recalls"]


def test_spike_check_invalidates_cached_lookups(engine: Engine) -> None:
    before = get_cache().version()
    spikes.run_spike_check(engine, date(2026, 12, 1))
    assert get_cache().version() == before + 1


def test_vin_decode_is_cached(engine: Engine) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json=vpic_result())

    decoder = VinDecoder(
        httpx.Client(transport=httpx.MockTransport(handler), base_url="https://v/")
    )
    first = decoder.decode(VALID_VIN)
    second = decoder.decode(VALID_VIN.lower())

    assert second == first
    assert len(calls) == 1


def test_vin_not_decoded_is_not_cached() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    decoder = VinDecoder(
        httpx.Client(transport=httpx.MockTransport(handler), base_url="https://v/")
    )
    for _ in range(2):
        with pytest.raises(Exception, match="unavailable"):
            decoder.decode(VALID_VIN)
    assert len(calls) == 2


def test_lookup_and_vin_work_with_redis_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:1/0")
    get_settings.cache_clear()
    get_cache.cache_clear()
    try:
        assert _lookup(client)["recalls"] == []
        decoder = VinDecoder(
            httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=vpic_result())),
                base_url="https://v/",
            )
        )
        assert decoder.decode(VALID_VIN).vin == VALID_VIN
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        get_cache.cache_clear()
