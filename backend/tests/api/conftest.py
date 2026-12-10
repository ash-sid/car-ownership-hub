"""API test helpers: a fake VIN decoder and logged-in clients."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from carhub.api.deps import get_vin_decoder
from carhub.api.main import create_app
from carhub.services.vin import DecodedVin, VinNotDecodedError, normalize_vin

KNOWN_VINS = {
    "1HGCM82633A004352": ("HONDA", "Accord", 2003),
    "2T3W1RFV5MW123456": ("TOYOTA", "RAV4", 2021),
}


class FakeVinDecoder:
    """Decodes a fixed set of VINs without calling vPIC."""

    def decode(self, vin: str) -> DecodedVin:
        vin = normalize_vin(vin)
        if vin not in KNOWN_VINS:
            raise VinNotDecodedError("Couldn't identify the vehicle from this VIN.")
        make, model, year = KNOWN_VINS[vin]
        return DecodedVin(
            vin=vin,
            make=make,
            model=model,
            model_year=year,
            trim=None,
            body_class=None,
            vehicle_type=None,
            manufacturer=None,
            check_digit_valid=True,
            warnings=[],
        )


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_vin_decoder] = FakeVinDecoder
    with TestClient(app) as client:
        yield client


def _headers_for(client: TestClient, email: str) -> dict[str, str]:
    password = "a long test passphrase"
    response = client.post("/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    token = client.post("/auth/token", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {token.json()['access_token']}"}


@pytest.fixture
def owner(api: TestClient) -> dict[str, str]:
    """Auth headers for a registered user."""
    return _headers_for(api, "owner@example.com")


@pytest.fixture
def stranger(api: TestClient) -> dict[str, str]:
    """Auth headers for a second, unrelated user."""
    return _headers_for(api, "stranger@example.com")
