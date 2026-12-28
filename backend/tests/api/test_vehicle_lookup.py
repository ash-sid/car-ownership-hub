from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from carhub.pipeline import (
    aliases,
    nhtsa_communications,
    nhtsa_complaints,
    nhtsa_recalls,
    tc_recalls,
)

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture
def loaded(engine: Engine) -> None:
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")
    nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
    nhtsa_complaints.run(engine, FIXTURES / "nhtsa_complaints_sample.txt")


@pytest.mark.usefixtures("loaded")
def test_lookup_returns_recalls_for_the_model_year(client: TestClient) -> None:
    response = client.get(
        "/vehicles/lookup", params={"make": "honda", "model": "civic", "year": 2021}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["vehicle"] == {
        "make": "honda",
        "model": "civic",
        "year": 2021,
        "make_key": "HONDA",
        "model_key": "CIVIC",
    }
    [recall] = body["recalls"]
    assert recall["source"] == "TC"
    assert recall["campaign_number"] == "2023123"
    assert recall["component"] == "Brakes"
    assert recall["recall_date"] == "2023-03-14"


@pytest.mark.usefixtures("loaded")
def test_lookup_matches_names_loosely(client: TestClient) -> None:
    response = client.get(
        "/vehicles/lookup", params={"make": "Ford", "model": "F150", "year": 2020}
    )
    [recall] = response.json()["recalls"]
    assert recall["campaign_number"] == "23V300000"
    assert recall["model"] == "F-150"


@pytest.mark.usefixtures("loaded")
def test_lookup_applies_aliases(client: TestClient, engine: Engine, tmp_path: Path) -> None:
    alias_file = tmp_path / "aliases.csv"
    alias_file.write_text("make,model,canonical_make,canonical_model\nTOYO,,TOYOTA,\n")
    aliases.run(engine, alias_file)

    response = client.get(
        "/vehicles/lookup", params={"make": "Toyo", "model": "RAV-4", "year": 2021}
    )

    assert response.json()["vehicle"]["make_key"] == "TOYOTA"
    [recall] = response.json()["recalls"]
    assert recall["component"] == "STEERING; SUSPENSION:FRONT"


@pytest.mark.usefixtures("loaded")
def test_lookup_summarizes_complaints_per_complaint_not_per_line(client: TestClient) -> None:
    response = client.get(
        "/vehicles/lookup", params={"make": "Honda", "model": "CR-V", "year": 2017}
    )

    complaints = response.json()["complaints"]
    # Three lines, but 1001 and 1002 share an ODI number: two complaints.
    assert complaints["total"] == 2
    assert (complaints["crashes"], complaints["fires"], complaints["injuries"]) == (1, 1, 1)
    assert complaints["deaths"] == 0
    assert complaints["latest_received"] == "2023-01-10"
    assert complaints["top_components"] == [
        {"component": "ENGINE", "count": 2},
        {"component": "ELECTRICAL SYSTEM", "count": 1},
    ]


@pytest.mark.usefixtures("loaded")
def test_lookup_for_unknown_vehicle_is_empty(client: TestClient) -> None:
    response = client.get(
        "/vehicles/lookup", params={"make": "Nope", "model": "Nada", "year": 2020}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["recalls"] == []
    assert body["complaints"]["total"] == 0
    assert body["complaints"]["top_components"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"make": "", "model": "Civic", "year": 2020},
        {"make": "Honda", "model": "Civic", "year": 1800},
        {"make": "Honda", "model": "Civic"},
        {"make": "Honda", "model": "x" * 101, "year": 2020},
    ],
)
def test_lookup_validates_input(client: TestClient, params: dict[str, object]) -> None:
    assert client.get("/vehicles/lookup", params=params).status_code == 422


@pytest.mark.usefixtures("loaded")
def test_lookup_returns_a_notice_for_the_make(client: TestClient) -> None:
    body = client.get(
        "/vehicles/lookup", params={"make": "toyota", "model": "rav4", "year": 2021}
    ).json()

    urls = [c["url"] for c in body["notice"]["vin_checks"]]
    assert urls == ["https://www.nhtsa.gov/recalls", "https://www.toyota.com/recall/", None]


@pytest.mark.usefixtures("loaded")
def test_lookup_notice_is_present_when_the_answer_comes_from_the_cache(client: TestClient) -> None:
    params = {"make": "toyota", "model": "rav4", "year": 2021}
    client.get("/vehicles/lookup", params=params)

    again = client.get("/vehicles/lookup", params=params).json()

    assert len(again["notice"]["vin_checks"]) == 3


@pytest.fixture
def with_communications(engine: Engine) -> None:
    nhtsa_communications.run(engine, FIXTURES / "nhtsa_communications_sample.txt")


@pytest.mark.usefixtures("with_communications")
def test_lookup_lists_the_possible_free_repair_for_the_infiniti_q50(client: TestClient) -> None:
    params = {"make": "infiniti", "model": "q50", "year": 2017}

    body = client.get("/vehicles/lookup", params=params).json()

    [program] = body["free_repairs"]
    assert program["nhtsa_id"] == 11014069
    assert (program["kind"], program["kind_source"]) == ("extension", "text")
    assert "turbocharger" in program["excerpt"]
    assert "*****" not in program["excerpt"]
    assert program["record_url"] == "https://static.nhtsa.gov/odi/tsbs/2025/MC-11014069-0001.pdf"
    assert program["search_url"].startswith("https://www.nhtsa.gov/search?q=P4A05")
    assert body["other_communications"] == {"total": 0, "by_component": []}


@pytest.mark.usefixtures("with_communications")
def test_lookup_returns_the_communications_again_from_the_cache(client: TestClient) -> None:
    params = {"make": "infiniti", "model": "q50", "year": 2017}
    first = client.get("/vehicles/lookup", params=params).json()

    second = client.get("/vehicles/lookup", params=params).json()

    assert second["free_repairs"] == first["free_repairs"] != []
    assert second["other_communications"] == first["other_communications"]


@pytest.mark.usefixtures("with_communications")
def test_lookup_outside_the_covered_years_lists_nothing(client: TestClient) -> None:
    body = client.get(
        "/vehicles/lookup", params={"make": "infiniti", "model": "q50", "year": 2019}
    ).json()

    assert body["free_repairs"] == []
