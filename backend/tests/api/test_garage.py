from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import OdometerReading
from carhub.pipeline import nhtsa_communications

Headers = dict[str, str]


def add(api: TestClient, headers: Headers, **body: object) -> dict[str, object]:
    response = api.post("/garage/vehicles", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_garage_requires_login(api: TestClient) -> None:
    assert api.get("/garage/vehicles").status_code == 401
    assert api.post("/garage/vehicles", json={"vin": "1HGCM82633A004352"}).status_code == 401


def test_add_by_make_model_year(api: TestClient, owner: Headers) -> None:
    vehicle = add(api, owner, make="chevy", model="Silverado 1500", year=2019, nickname=" Truck ")

    assert (vehicle["make"], vehicle["model"], vehicle["model_year"]) == (
        "CHEVY",
        "SILVERADO 1500",
        2019,
    )
    assert (vehicle["make_key"], vehicle["model_key"]) == ("CHEVY", "SILVERADO1500")
    assert vehicle["nickname"] == "Truck"
    assert vehicle["vin"] is None


def test_add_by_vin_decodes_it(api: TestClient, owner: Headers) -> None:
    vehicle = add(api, owner, vin="1hgcm82633a004352")
    assert vehicle["vin"] == "1HGCM82633A004352"
    assert (vehicle["make"], vehicle["model"], vehicle["model_year"]) == ("HONDA", "ACCORD", 2003)


def test_add_with_vin_and_full_name_skips_decoding(api: TestClient, owner: Headers) -> None:
    # Not in the fake decoder, so this only works if decoding is skipped.
    vehicle = add(api, owner, vin="WVWZZZ1KZAW000001", make="Volkswagen", model="Golf", year=2010)
    assert vehicle["model"] == "GOLF"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({}, 422),
        ({"make": "Honda", "model": "Civic"}, 422),
        ({"vin": "TOO-SHORT"}, 422),
        ({"vin": "1HGCM82633A004353"}, 404),
    ],
)
def test_add_rejects_bad_input(
    api: TestClient, owner: Headers, body: dict[str, object], status: int
) -> None:
    assert api.post("/garage/vehicles", json=body, headers=owner).status_code == status


def test_same_vin_twice_is_a_conflict(api: TestClient, owner: Headers, stranger: Headers) -> None:
    add(api, owner, vin="1HGCM82633A004352")
    again = api.post("/garage/vehicles", json={"vin": "1HGCM82633A004352"}, headers=owner)
    assert again.status_code == 409
    # Another user can own (or have owned) the same car.
    add(api, stranger, vin="1HGCM82633A004352")


def test_list_get_update_delete(api: TestClient, owner: Headers) -> None:
    first = add(api, owner, make="Honda", model="Civic", year=2020)
    second = add(api, owner, vin="2T3W1RFV5MW123456")

    listed = api.get("/garage/vehicles", headers=owner).json()
    assert [v["id"] for v in listed] == [first["id"], second["id"]]

    url = f"/garage/vehicles/{first['id']}"
    assert api.get(url, headers=owner).json()["model"] == "CIVIC"
    assert api.patch(url, json={"nickname": "Daily"}, headers=owner).json()["nickname"] == "Daily"
    assert api.patch(url, json={"nickname": None}, headers=owner).json()["nickname"] is None

    assert api.delete(url, headers=owner).status_code == 204
    assert api.get(url, headers=owner).status_code == 404
    assert [v["id"] for v in api.get("/garage/vehicles", headers=owner).json()] == [second["id"]]


def test_other_users_vehicles_are_invisible(
    api: TestClient, owner: Headers, stranger: Headers
) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}"

    assert api.get("/garage/vehicles", headers=stranger).json() == []
    assert api.get(url, headers=stranger).status_code == 404
    assert api.patch(url, json={"nickname": "Mine"}, headers=stranger).status_code == 404
    assert api.delete(url, headers=stranger).status_code == 404
    assert api.post(f"{url}/odometer", json={"km": 1}, headers=stranger).status_code == 404
    assert api.get(url, headers=owner).status_code == 200


def test_odometer_readings(api: TestClient, owner: Headers) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}/odometer"
    today = date.today()

    created = api.post(
        url, json={"km": 10_000, "read_on": str(today - timedelta(days=30))}, headers=owner
    )
    assert created.status_code == 201
    assert api.post(url, json={"km": 11_500}, headers=owner).json()["read_on"] == str(today)

    readings = api.get(url, headers=owner).json()
    assert [(r["km"], r["read_on"]) for r in readings] == [
        (10_000, str(today - timedelta(days=30))),
        (11_500, str(today)),
    ]


@pytest.mark.parametrize(
    ("km", "days_ago", "message"),
    [
        (9_000, 10, "less than an earlier reading"),
        (12_000, 40, "more than a later reading"),
        (20_000, -2, "in the future"),
        (-1, 0, None),
    ],
)
def test_odometer_rejects_impossible_readings(
    api: TestClient, owner: Headers, km: int, days_ago: int, message: str | None
) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}/odometer"
    today = date.today()
    api.post(url, json={"km": 10_000, "read_on": str(today - timedelta(days=30))}, headers=owner)

    response = api.post(
        url, json={"km": km, "read_on": str(today - timedelta(days=days_ago))}, headers=owner
    )

    assert response.status_code == 422
    if message:
        assert message in response.json()["detail"]


def test_deleting_a_vehicle_deletes_its_readings(
    api: TestClient, owner: Headers, session: Session
) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    api.post(f"/garage/vehicles/{vehicle['id']}/odometer", json={"km": 5}, headers=owner)
    assert session.scalar(select(func.count()).select_from(OdometerReading)) == 1

    assert api.delete(f"/garage/vehicles/{vehicle['id']}", headers=owner).status_code == 204

    assert session.scalar(select(func.count()).select_from(OdometerReading)) == 0


def test_a_mistyped_reading_can_be_deleted_so_later_ones_are_accepted(
    api: TestClient, owner: Headers
) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}/odometer"
    today = date.today()
    wrong = api.post(url, json={"km": 500_000, "read_on": str(today)}, headers=owner).json()
    later = {"km": 50_000, "read_on": str(today)}
    assert api.post(url, json=later, headers=owner).status_code == 422

    assert api.delete(f"{url}/{wrong['id']}", headers=owner).status_code == 204

    assert api.post(url, json=later, headers=owner).status_code == 201
    assert api.delete(f"{url}/{wrong['id']}", headers=owner).status_code == 404


def test_someone_elses_reading_cannot_be_deleted(
    api: TestClient, owner: Headers, stranger: Headers
) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}/odometer"
    reading = api.post(url, json={"km": 1000}, headers=owner).json()

    assert api.delete(f"{url}/{reading['id']}", headers=stranger).status_code == 404
    assert len(api.get(url, headers=owner).json()) == 1


def test_a_reading_dated_a_day_ahead_of_the_server_is_accepted(
    api: TestClient, owner: Headers
) -> None:
    """Owners east of Greenwich can be a day ahead of the server's UTC date."""
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020)
    url = f"/garage/vehicles/{vehicle['id']}/odometer"
    tomorrow = str(date.today() + timedelta(days=1))
    assert api.post(url, json={"km": 1000, "read_on": tomorrow}, headers=owner).status_code == 201


def test_a_line_break_in_a_nickname_is_flattened(api: TestClient, owner: Headers) -> None:
    vehicle = add(api, owner, make="Honda", model="Civic", year=2020, nickname="My\r\ncar  ")
    assert vehicle["nickname"] == "My car"
    renamed = api.patch(
        f"/garage/vehicles/{vehicle['id']}", json={"nickname": "a\nb"}, headers=owner
    ).json()
    assert renamed["nickname"] == "a b"


def _load_communications(engine: Engine) -> None:
    nhtsa_communications.run(
        engine,
        Path(__file__).resolve().parent.parent / "fixtures" / "nhtsa_communications_sample.txt",
    )


def test_a_saved_car_lists_its_possible_free_repairs(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    _load_communications(engine)
    car = add(api, owner, make="Infiniti", model="Q50", year=2017)

    response = api.get(f"/garage/vehicles/{car['id']}/communications", headers=owner)

    assert response.status_code == 200
    body = response.json()
    [program] = body["free_repairs"]
    assert (program["nhtsa_id"], program["kind"], program["kind_source"]) == (
        11014069,
        "extension",
        "text",
    )
    assert body["other_communications"] == {"total": 0, "by_component": []}


def test_a_saved_car_with_no_matches_gets_empty_lists(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    _load_communications(engine)
    car = add(api, owner, make="Infiniti", model="Q50", year=2019)

    body = api.get(f"/garage/vehicles/{car['id']}/communications", headers=owner).json()

    assert body == {"free_repairs": [], "other_communications": {"total": 0, "by_component": []}}


def test_communications_of_someone_elses_car_are_not_found(
    api: TestClient, owner: Headers, stranger: Headers
) -> None:
    car = add(api, owner, make="Infiniti", model="Q50", year=2017)
    url = f"/garage/vehicles/{car['id']}/communications"

    assert api.get(url, headers=stranger).status_code == 404
    assert api.get(url).status_code == 401


def test_a_saved_car_counts_its_ordinary_bulletins(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    _load_communications(engine)
    car = add(api, owner, make="Honda", model="Accord", year=2003)

    body = api.get(f"/garage/vehicles/{car['id']}/communications", headers=owner).json()

    assert body["free_repairs"] == []
    assert body["other_communications"]["total"] == 1
    assert body["other_communications"]["by_component"] == [{"component": "Equipment", "count": 1}]
