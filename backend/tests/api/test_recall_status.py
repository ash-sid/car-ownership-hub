from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from carhub.pipeline import nhtsa_recalls, tc_recalls

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"

Headers = dict[str, str]


@pytest.fixture
def civic(api: TestClient, owner: Headers, engine: Engine) -> tuple[int, int]:
    """A 2021 Civic with one matched recall: (vehicle id, recall id)."""
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")
    response = api.post(
        "/garage/vehicles", json={"make": "Honda", "model": "Civic", "year": 2021}, headers=owner
    )
    vehicle_id = response.json()["id"]
    [recall] = api.get(f"/garage/vehicles/{vehicle_id}/recalls", headers=owner).json()["recalls"]
    return vehicle_id, recall["id"]


def patch(api: TestClient, headers: Headers, ids: tuple[int, int], body: object) -> dict[str, Any]:
    vehicle_id, recall_id = ids
    response = api.patch(
        f"/garage/vehicles/{vehicle_id}/recalls/{recall_id}", json=body, headers=headers
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def counts(api: TestClient, headers: Headers, vehicle_id: int) -> tuple[int, int]:
    body = api.get(f"/garage/vehicles/{vehicle_id}", headers=headers).json()
    return body["recall_count"], body["recalls_needing_attention"]


def test_new_matches_need_attention(
    api: TestClient, owner: Headers, civic: tuple[int, int]
) -> None:
    assert counts(api, owner, civic[0]) == (1, 1)
    [listed] = api.get("/garage/vehicles", headers=owner).json()
    assert (listed["recall_count"], listed["recalls_needing_attention"]) == (1, 1)


def test_marking_a_recall_fixed(api: TestClient, owner: Headers, civic: tuple[int, int]) -> None:
    updated = patch(api, owner, civic, {"status": "fixed", "note": "  Done at dealer  "})

    assert updated["status"] == "fixed"
    assert updated["note"] == "Done at dealer"
    assert updated["status_set_at"]
    assert updated["campaign_number"] == "2023123"
    assert counts(api, owner, civic[0]) == (1, 0)


def test_status_time_only_changes_with_the_status(
    api: TestClient, owner: Headers, civic: tuple[int, int]
) -> None:
    first = patch(api, owner, civic, {"status": "not_applicable"})
    again = patch(api, owner, civic, {"status": "not_applicable", "note": "VIN check clear"})
    note_only = patch(api, owner, civic, {"note": None})

    assert first["status_set_at"] == again["status_set_at"] == note_only["status_set_at"]
    assert again["note"] == "VIN check clear"
    assert note_only["note"] is None
    assert note_only["status"] == "not_applicable"


def test_note_alone_keeps_the_status(
    api: TestClient, owner: Headers, civic: tuple[int, int]
) -> None:
    updated = patch(api, owner, civic, {"note": "Booked for Friday"})

    assert (updated["status"], updated["status_set_at"]) == ("needs_attention", None)


def test_recalls_can_be_filtered_by_status(
    api: TestClient, owner: Headers, civic: tuple[int, int]
) -> None:
    url = f"/garage/vehicles/{civic[0]}/recalls"
    patch(api, owner, civic, {"status": "fixed"})

    assert api.get(url, params={"status": "needs_attention"}, headers=owner).json()["recalls"] == []
    assert len(api.get(url, params={"status": "fixed"}, headers=owner).json()["recalls"]) == 1
    assert api.get(url, params={"status": "bogus"}, headers=owner).status_code == 422


@pytest.mark.parametrize(
    "body",
    [{}, {"status": None}, {"status": "repaired"}, {"note": "x" * 501}],
)
def test_invalid_updates_are_rejected(
    api: TestClient, owner: Headers, civic: tuple[int, int], body: object
) -> None:
    vehicle_id, recall_id = civic
    response = api.patch(
        f"/garage/vehicles/{vehicle_id}/recalls/{recall_id}", json=body, headers=owner
    )
    assert response.status_code == 422


def test_unmatched_recall_or_strangers_vehicle_is_404(
    api: TestClient, owner: Headers, stranger: Headers, civic: tuple[int, int], engine: Engine
) -> None:
    nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
    vehicle_id, recall_id = civic
    url = f"/garage/vehicles/{vehicle_id}/recalls"

    assert api.patch(f"{url}/999999", json={"status": "fixed"}, headers=owner).status_code == 404
    assert (
        api.patch(f"{url}/{recall_id}", json={"status": "fixed"}, headers=stranger).status_code
        == 404
    )
    assert counts(api, owner, vehicle_id) == (1, 1)


def test_lookup_recalls_link_to_the_official_page(api: TestClient, engine: Engine) -> None:
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")

    body = api.get("/vehicles/lookup", params={"make": "Honda", "model": "Civic", "year": 2021})

    [recall] = body.json()["recalls"]
    assert recall["official_url"] == (
        "https://wwwapps.tc.gc.ca/Saf-Sec-Sur/7/VRDB-BDRV/search-recherche/"
        "detail.aspx?lang=eng&rn=2023123"
    )
