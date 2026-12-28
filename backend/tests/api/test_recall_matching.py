from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import VehicleRecallMatch
from carhub.pipeline import aliases, nhtsa_recalls, tc_recalls
from carhub.services import matching

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
TC = FIXTURES / "tc_recalls_sample.csv"
NHTSA = FIXTURES / "nhtsa_recalls_sample.txt"

Headers = dict[str, str]


def add(api: TestClient, headers: Headers, make: str, model: str, year: int) -> int:
    response = api.post(
        "/garage/vehicles", json={"make": make, "model": model, "year": year}, headers=headers
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def recalls_of(api: TestClient, headers: Headers, vehicle_id: int) -> list[str]:
    response = api.get(f"/garage/vehicles/{vehicle_id}/recalls", headers=headers)
    assert response.status_code == 200, response.text
    return [f"{r['source']}:{r['campaign_number']}" for r in response.json()["recalls"]]


def match_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(VehicleRecallMatch)) or 0


def test_new_vehicle_is_matched_against_existing_recalls(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    tc_recalls.run(engine, TC)
    nhtsa_recalls.run(engine, NHTSA)

    civic = add(api, owner, "Honda", "Civic", 2021)
    rav4 = add(api, owner, "toyota", "rav-4", 2021)
    old_civic = add(api, owner, "Honda", "Civic", 2015)

    assert recalls_of(api, owner, civic) == ["TC:2023123"]
    assert recalls_of(api, owner, rav4) == ["NHTSA:23V123000"]
    assert recalls_of(api, owner, old_civic) == []

    garage = {v["id"]: v["recall_count"] for v in api.get("/garage/vehicles", headers=owner).json()}
    assert garage == {civic: 1, rav4: 1, old_civic: 0}
    assert api.get(f"/garage/vehicles/{civic}", headers=owner).json()["recall_count"] == 1


def test_matched_recall_includes_details_and_match_time(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    nhtsa_recalls.run(engine, NHTSA)
    rav4 = add(api, owner, "Toyota", "RAV4", 2021)

    body = api.get(f"/garage/vehicles/{rav4}/recalls", headers=owner).json()
    [recall] = body["recalls"]

    assert body["vehicle_id"] == rav4
    assert recall["component"] == "STEERING; SUSPENSION:FRONT"
    assert recall["remedy"] == "Dealers will repair."
    assert recall["matched_at"]
    assert recall["status"] == "needs_attention"
    assert recall["official_url"] == "https://www.nhtsa.gov/recalls?nhtsaId=23V123000"
    assert "already been repaired" in body["notice"]["disclaimer"]
    assert body["notice"]["vin_checks"][0]["url"] == "https://www.nhtsa.gov/recalls"
    assert body["notice"]["vin_checks"][1]["url"] == "https://www.toyota.com/recall/"


def test_ingest_matches_new_recalls_to_saved_vehicles(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    civic = add(api, owner, "Honda", "Civic", 2020)
    assert recalls_of(api, owner, civic) == []

    tc_recalls.run(engine, TC)

    assert recalls_of(api, owner, civic) == ["TC:2023123"]


def test_rerunning_ingest_and_matching_never_duplicates_matches(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    add(api, owner, "Honda", "Civic", 2020)
    add(api, owner, "Honda", "Civic", 2021)
    tc_recalls.run(engine, TC)
    assert match_count(session) == 2

    tc_recalls.run(engine, TC)
    with engine.begin() as conn:
        assert matching.match(conn) == []
        assert matching.match(conn) == []

    assert match_count(session) == 2


def test_alias_reload_creates_newly_possible_matches(
    api: TestClient, owner: Headers, engine: Engine, tmp_path: Path
) -> None:
    tc_recalls.run(engine, TC)
    gle = add(api, owner, "Mercedes-Benz", "GLE Class", 2022)
    assert recalls_of(api, owner, gle) == []  # TC lists it as "GLE 350"

    alias_file = tmp_path / "aliases.csv"
    alias_file.write_text(
        "make,model,canonical_make,canonical_model\nMERCEDES-BENZ,GLE 350,MERCEDES-BENZ,GLE CLASS\n"
    )
    aliases.run(engine, alias_file)

    assert recalls_of(api, owner, gle) == ["TC:2024004"]


def test_match_can_be_limited_to_some_vehicles_or_recalls(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    tc_recalls.run(engine, TC)
    with engine.begin() as conn:
        matching.match(conn)  # nothing to match yet
    civic_2020 = add(api, owner, "Honda", "Civic", 2020)
    civic_2021 = add(api, owner, "Honda", "Civic", 2021)
    session.execute(VehicleRecallMatch.__table__.delete())
    session.commit()

    with engine.begin() as conn:
        assert len(matching.match(conn, vehicle_ids=[civic_2020])) == 1
        assert len(matching.match(conn, vehicle_ids=[civic_2021], recall_ids=[-1])) == 0
        assert len(matching.match(conn)) == 1


@pytest.mark.usefixtures("owner")
def test_strangers_cannot_see_a_vehicles_recalls(
    api: TestClient, owner: Headers, stranger: Headers
) -> None:
    civic = add(api, owner, "Honda", "Civic", 2020)
    assert api.get(f"/garage/vehicles/{civic}/recalls", headers=stranger).status_code == 404
