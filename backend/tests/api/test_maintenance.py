"""Service log, intervals and maintenance status in the garage."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from carhub.api.deps import get_today

Headers = dict[str, str]
TODAY = date(2026, 12, 16)


@pytest.fixture(autouse=True)
def _frozen_today(api: TestClient) -> None:
    api.app.dependency_overrides[get_today] = lambda: TODAY  # type: ignore[attr-defined]


@pytest.fixture
def car(api: TestClient, owner: Headers) -> str:
    response = api.post(
        "/garage/vehicles", json={"make": "Honda", "model": "CR-V", "year": 2017}, headers=owner
    )
    assert response.status_code == 201, response.text
    return f"/garage/vehicles/{response.json()['id']}"


def post(api: TestClient, url: str, headers: Headers, **body: object) -> dict[str, object]:
    response = api.post(url, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_service_types_listed(api: TestClient, owner: Headers) -> None:
    types = api.get("/garage/service-types", headers=owner).json()
    assert types[0] == {"value": "oil_change", "label": "Oil change"}
    assert types[-1] == {"value": "other", "label": "Other"}
    assert len(types) == 14


def test_log_service_records_odometer(api: TestClient, owner: Headers, car: str) -> None:
    log = post(
        api,
        f"{car}/services",
        owner,
        service_type="oil_change",
        serviced_on="2026-12-01",
        km=12_000,
    )
    assert log["service_type"] == "oil_change"
    assert log["km"] == 12_000
    readings = api.get(f"{car}/odometer", headers=owner).json()
    assert [(r["read_on"], r["km"]) for r in readings] == [("2026-12-01", 12_000)]


def test_log_service_same_day_same_km_no_duplicate_reading(
    api: TestClient, owner: Headers, car: str
) -> None:
    post(api, f"{car}/odometer", owner, km=12_000, read_on="2026-12-01")
    post(
        api,
        f"{car}/services",
        owner,
        service_type="oil_change",
        serviced_on="2026-12-01",
        km=12_000,
    )
    assert len(api.get(f"{car}/odometer", headers=owner).json()) == 1


def test_log_service_conflicting_km_is_422_and_not_saved(
    api: TestClient, owner: Headers, car: str
) -> None:
    post(api, f"{car}/odometer", owner, km=20_000, read_on="2026-11-01")
    response = api.post(
        f"{car}/services",
        json={"service_type": "oil_change", "serviced_on": "2026-12-01", "km": 15_000},
        headers=owner,
    )
    assert response.status_code == 422
    assert "earlier reading" in response.json()["detail"]
    assert api.get(f"{car}/services", headers=owner).json() == []


def test_log_service_defaults_to_today_and_rejects_future(
    api: TestClient, owner: Headers, car: str
) -> None:
    assert (
        post(api, f"{car}/services", owner, service_type="battery")["serviced_on"] == "2026-12-16"
    )
    response = api.post(
        f"{car}/services",
        json={"service_type": "battery", "serviced_on": "2026-12-18"},
        headers=owner,
    )
    assert response.status_code == 422


def test_other_needs_label(api: TestClient, owner: Headers, car: str) -> None:
    for body in ({"service_type": "other"}, {"service_type": "oil_change", "label": "Oil"}):
        assert api.post(f"{car}/services", json=body, headers=owner).status_code == 422
    log = post(api, f"{car}/services", owner, service_type="other", label=" Timing belt ")
    assert log["label"] == "Timing belt"


def test_punctuation_only_label_is_rejected(api: TestClient, owner: Headers, car: str) -> None:
    body = {"service_type": "other", "label": "?!-", "every_months": 6}
    assert api.post(f"{car}/intervals", json=body, headers=owner).status_code == 422


def test_labels_in_other_scripts_are_different_services(
    api: TestClient, owner: Headers, car: str
) -> None:
    for label in ("Замена масла", "Ремень ГРМ"):
        post(api, f"{car}/intervals", owner, service_type="other", label=label, every_months=6)
    post(api, f"{car}/services", owner, service_type="other", label="Замена масла")
    intervals = api.get(f"{car}/maintenance", headers=owner).json()["intervals"]
    by_label = {i["label"]: i["status"] for i in intervals}
    assert by_label["Замена масла"] != "no_history"
    assert by_label["Ремень ГРМ"] == "no_history"


def test_services_listed_newest_first_and_deletable(
    api: TestClient, owner: Headers, car: str
) -> None:
    old = post(api, f"{car}/services", owner, service_type="battery", serviced_on="2025-01-01")
    new = post(api, f"{car}/services", owner, service_type="battery", serviced_on="2026-01-01")
    listed = api.get(f"{car}/services", headers=owner).json()
    assert [s["id"] for s in listed] == [new["id"], old["id"]]
    assert api.delete(f"{car}/services/{old['id']}", headers=owner).status_code == 204
    assert api.delete(f"{car}/services/{old['id']}", headers=owner).status_code == 404
    assert len(api.get(f"{car}/odometer", headers=owner).json()) == 0


def test_interval_with_last_done_creates_log(api: TestClient, owner: Headers, car: str) -> None:
    interval = post(
        api,
        f"{car}/intervals",
        owner,
        service_type="oil_change",
        every_km=8_000,
        every_months=12,
        last_done_on="2026-07-01",
        last_done_km=15_000,
    )
    assert interval["every_km"] == 8_000
    services = api.get(f"{car}/services", headers=owner).json()
    assert [(s["serviced_on"], s["km"]) for s in services] == [("2026-07-01", 15_000)]


def test_interval_needs_a_limit(api: TestClient, owner: Headers, car: str) -> None:
    response = api.post(f"{car}/intervals", json={"service_type": "oil_change"}, headers=owner)
    assert response.status_code == 422


def test_duplicate_interval_is_409(api: TestClient, owner: Headers, car: str) -> None:
    post(api, f"{car}/intervals", owner, service_type="other", label="Timing belt", every_months=60)
    response = api.post(
        f"{car}/intervals",
        json={"service_type": "other", "label": "timing  belt", "every_months": 72},
        headers=owner,
    )
    assert response.status_code == 409


def test_interval_update_and_delete(api: TestClient, owner: Headers, car: str) -> None:
    interval = post(api, f"{car}/intervals", owner, service_type="coolant", every_months=60)
    url = f"{car}/intervals/{interval['id']}"
    updated = api.patch(url, json={"every_km": 100_000, "every_months": None}, headers=owner)
    assert updated.status_code == 200, updated.text
    assert (updated.json()["every_km"], updated.json()["every_months"]) == (100_000, None)
    cleared = api.patch(url, json={"every_km": None}, headers=owner)
    assert cleared.status_code == 422
    assert api.delete(url, headers=owner).status_code == 204
    assert api.get(f"{car}/intervals", headers=owner).json() == []


def test_maintenance_status_end_to_end(api: TestClient, owner: Headers, car: str) -> None:
    post(api, f"{car}/odometer", owner, km=10_000, read_on="2026-01-01")
    post(
        api,
        f"{car}/intervals",
        owner,
        service_type="oil_change",
        every_km=8_000,
        every_months=12,
        last_done_on="2026-07-01",
        last_done_km=15_000,
    )
    post(api, f"{car}/intervals", owner, service_type="cabin_air_filter", every_months=12)

    status = api.get(f"{car}/maintenance", headers=owner).json()

    assert status["estimated_km"]["km"] == 19_641
    assert status["estimated_km"]["as_of"] == "2026-12-16"
    oil, cabin = status["intervals"]
    assert oil["status"] == "ok"
    assert (oil["due_km"], oil["due_on"]) == (23_000, "2027-07-01")
    assert (oil["last_done_on"], oil["last_done_km"]) == ("2026-07-01", 15_000)
    assert cabin["status"] == "no_history"


def test_strangers_get_404(api: TestClient, owner: Headers, stranger: Headers, car: str) -> None:
    log = post(api, f"{car}/services", owner, service_type="battery")
    interval = post(api, f"{car}/intervals", owner, service_type="battery", every_months=48)
    attempts = [
        api.get(f"{car}/services", headers=stranger),
        api.post(f"{car}/services", json={"service_type": "battery"}, headers=stranger),
        api.delete(f"{car}/services/{log['id']}", headers=stranger),
        api.get(f"{car}/intervals", headers=stranger),
        api.post(
            f"{car}/intervals",
            json={"service_type": "coolant", "every_months": 1},
            headers=stranger,
        ),
        api.patch(f"{car}/intervals/{interval['id']}", json={"every_months": 2}, headers=stranger),
        api.delete(f"{car}/intervals/{interval['id']}", headers=stranger),
        api.get(f"{car}/maintenance", headers=stranger),
    ]
    assert [r.status_code for r in attempts] == [404] * len(attempts)


def test_a_line_break_in_a_service_label_is_flattened(
    api: TestClient, owner: Headers, car: str
) -> None:
    log = post(api, f"{car}/services", owner, service_type="other", label="Timing\nbelt")
    assert log["label"] == "Timing belt"
