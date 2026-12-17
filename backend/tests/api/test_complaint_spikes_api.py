"""Complaint spikes shown in the public lookup and in the garage."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from carhub.api.deps import get_today
from carhub.models import ComplaintSpike
from carhub.services.spikes import LIMITED_HISTORY_NOTE

Headers = dict[str, str]


@pytest.fixture(autouse=True)
def _frozen_today(api: TestClient) -> None:
    api.app.dependency_overrides[get_today] = lambda: date(2026, 12, 16)  # type: ignore[attr-defined]


def spike(session: Session, period: date, system: str = "ENGINE", *, limited: bool = False) -> None:
    session.add(
        ComplaintSpike(
            make_key="HONDA",
            model_key="ODYSSEY",
            model_year=2024,
            system=system,
            period=period,
            count=13,
            baseline_mean=3.25,
            baseline_std=2.5,
            limited_history=limited,
        )
    )
    session.commit()


@pytest.fixture
def odyssey_spikes(session: Session) -> None:
    spike(session, date(2026, 11, 1), limited=True)
    spike(session, date(2025, 12, 1), "STEERING")
    spike(session, date(2025, 11, 1), "AIR BAGS")  # more than 12 months back


def test_lookup_lists_recent_spikes(api: TestClient, odyssey_spikes: None) -> None:
    response = api.get(
        "/vehicles/lookup", params={"make": "honda", "model": "odyssey", "year": 2024}
    )
    assert response.status_code == 200, response.text
    assert response.json()["complaint_spikes"] == [
        {
            "system": "ENGINE",
            "period": "2026-11-01",
            "count": 13,
            "baseline_mean": 3.25,
            "limited_history": True,
            "note": LIMITED_HISTORY_NOTE,
        },
        {
            "system": "STEERING",
            "period": "2025-12-01",
            "count": 13,
            "baseline_mean": 3.25,
            "limited_history": False,
            "note": None,
        },
    ]


def test_lookup_other_year_has_none(api: TestClient, odyssey_spikes: None) -> None:
    response = api.get(
        "/vehicles/lookup", params={"make": "honda", "model": "odyssey", "year": 2025}
    )
    assert response.json()["complaint_spikes"] == []


def test_garage_vehicle_spikes(
    api: TestClient, owner: Headers, stranger: Headers, odyssey_spikes: None
) -> None:
    added = api.post(
        "/garage/vehicles", json={"make": "Honda", "model": "Odyssey", "year": 2024}, headers=owner
    )
    url = f"/garage/vehicles/{added.json()['id']}/complaint-spikes"

    listed = api.get(url, headers=owner)

    assert listed.status_code == 200, listed.text
    assert [s["system"] for s in listed.json()] == ["ENGINE", "STEERING"]
    assert api.get(url, headers=stranger).status_code == 404
