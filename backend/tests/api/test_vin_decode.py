from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from carhub.api.deps import get_vin_decoder
from carhub.api.main import create_app
from carhub.pipeline import tc_recalls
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


FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def test_vin_recalls_lists_recalls_for_the_decoded_vehicle(
    client_with_vpic: ClientFactory, engine: Engine
) -> None:
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")
    client = client_with_vpic(
        httpx.Response(200, json=vpic_result(Make="HONDA", Model="Civic", ModelYear="2021"))
    )

    response = client.get(f"/vehicles/vin/{VALID_VIN}/recalls")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["vehicle"]["vin"], body["vehicle"]["model_year"]) == (VALID_VIN, 2021)
    assert [(r["source"], r["campaign_number"]) for r in body["recalls"]] == [("TC", "2023123")]
    assert body["recalls"][0]["official_url"].endswith("rn=2023123")
    assert "already been repaired" in body["notice"]["disclaimer"]
    assert [c["url"] for c in body["notice"]["vin_checks"]] == [
        "https://www.nhtsa.gov/recalls",
        "https://owners.honda.com/service-maintenance/recalls",
        None,
    ]


def test_vin_recalls_with_no_recalls(client_with_vpic: ClientFactory) -> None:
    client = client_with_vpic(httpx.Response(200, json=vpic_result()))

    body = client.get(f"/vehicles/vin/{VALID_VIN}/recalls").json()

    assert body["recalls"] == []
    assert body["vehicle"]["model"] == "Accord"


@pytest.mark.parametrize(
    ("path", "vpic_response", "expected_status"),
    [
        ("NOT-A-VIN", httpx.Response(200, json=vpic_result()), 422),
        (VALID_VIN, httpx.Response(200, json=vpic_result(Make="", Model="")), 404),
        (VALID_VIN, httpx.Response(502), 503),
    ],
)
def test_vin_recalls_errors(
    client_with_vpic: ClientFactory,
    path: str,
    vpic_response: httpx.Response,
    expected_status: int,
) -> None:
    client = client_with_vpic(vpic_response)
    assert client.get(f"/vehicles/vin/{path}/recalls").status_code == expected_status
