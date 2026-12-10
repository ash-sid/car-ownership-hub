from collections.abc import Callable, Iterator
from contextlib import ExitStack

import httpx
import pytest
from fastapi.testclient import TestClient

from carhub.api.deps import get_vin_decoder
from carhub.api.main import create_app
from carhub.services.vin import VinDecoder
from tests.services.test_vin import VALID_VIN, vpic_result

ClientFactory = Callable[[httpx.Response], TestClient]


@pytest.fixture
def client_with_vpic() -> Iterator[ClientFactory]:
    """Build an API client whose vPIC calls all return ``response``."""
    with ExitStack() as stack:

        def make(response: httpx.Response) -> TestClient:
            app = create_app()
            http = httpx.Client(
                transport=httpx.MockTransport(lambda _r: response),
                base_url="https://vpic.test/api",
            )
            stack.callback(http.close)
            decoder = VinDecoder(http)
            app.dependency_overrides[get_vin_decoder] = lambda: decoder
            return stack.enter_context(TestClient(app))

        yield make


def test_decode_vin_returns_vehicle_and_canonical_keys(client_with_vpic: ClientFactory) -> None:
    client = client_with_vpic(
        httpx.Response(200, json=vpic_result(Make="CHEVROLET", Model="Silverado"))
    )

    response = client.get(f"/vehicles/vin/{VALID_VIN.lower()}")

    assert response.status_code == 200
    body = response.json()
    assert body["vin"] == VALID_VIN
    assert (body["make"], body["model"], body["model_year"]) == ("CHEVROLET", "Silverado", 2003)
    assert (body["make_key"], body["model_key"]) == ("CHEVROLET", "SILVERADO")
    assert body["check_digit_valid"] is True


def test_decode_vin_rejects_malformed_vin(client_with_vpic: ClientFactory) -> None:
    client = client_with_vpic(httpx.Response(200, json=vpic_result()))
    response = client.get("/vehicles/vin/NOT-A-VIN")
    assert response.status_code == 422
    assert "17 letters and digits" in response.json()["detail"]


@pytest.mark.parametrize(
    ("vpic_response", "expected_status"),
    [
        (httpx.Response(200, json=vpic_result(Make="", Model="")), 404),
        (httpx.Response(503), 503),
    ],
)
def test_decode_vin_error_statuses(
    client_with_vpic: ClientFactory, vpic_response: httpx.Response, expected_status: int
) -> None:
    client = client_with_vpic(vpic_response)
    assert client.get(f"/vehicles/vin/{VALID_VIN}").status_code == expected_status
