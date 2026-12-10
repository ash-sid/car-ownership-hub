from collections.abc import Callable

import httpx
import pytest

from carhub.services.vin import (
    InvalidVinError,
    VinDecoder,
    VinDecodeUnavailableError,
    VinNotDecodedError,
    check_digit_valid,
    normalize_vin,
)

VALID_VIN = "1HGCM82633A004352"


def vpic_result(**overrides: str) -> dict[str, object]:
    result = {
        "Make": "HONDA",
        "Model": "Accord",
        "ModelYear": "2003",
        "Trim": "EX-V6",
        "BodyClass": "Coupe",
        "VehicleType": "PASSENGER CAR",
        "Manufacturer": "AMERICAN HONDA MOTOR CO., INC.",
        "ErrorCode": "0",
        "ErrorText": "0 - VIN decoded clean. Check Digit (9th position) is correct",
    }
    result.update(overrides)
    return {"Count": 1, "Results": [result]}


def decoder_returning(handler: Callable[[httpx.Request], httpx.Response]) -> VinDecoder:
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://vpic.test/api")
    return VinDecoder(client)


@pytest.mark.parametrize("raw", [" 1hgcm82633a004352 ", VALID_VIN])
def test_normalize_vin_uppercases_and_strips(raw: str) -> None:
    assert normalize_vin(raw) == VALID_VIN


@pytest.mark.parametrize("raw", ["", "1HGCM82633A00435", "1HGCM82633A0043521", "1HGCM82633A00435O"])
def test_normalize_vin_rejects_bad_format(raw: str) -> None:
    with pytest.raises(InvalidVinError):
        normalize_vin(raw)


@pytest.mark.parametrize(
    ("vin", "valid"),
    [(VALID_VIN, True), ("1HGCM82623A004352", False), ("11111111111111111", True)],
)
def test_check_digit(vin: str, valid: bool) -> None:
    assert check_digit_valid(vin) is valid


def test_decode_maps_vpic_fields() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=vpic_result())

    decoded = decoder_returning(handler).decode(VALID_VIN.lower())

    assert seen[0].url.path == f"/api/vehicles/DecodeVinValues/{VALID_VIN}"
    assert seen[0].url.params["format"] == "json"
    assert (decoded.make, decoded.model, decoded.model_year) == ("HONDA", "Accord", 2003)
    assert decoded.trim == "EX-V6"
    assert decoded.check_digit_valid is True
    assert decoded.warnings == []


def test_decode_passes_vpic_warnings_through() -> None:
    decoder = decoder_returning(
        lambda _r: httpx.Response(
            200,
            json=vpic_result(
                ErrorCode="1",
                ErrorText="1 - Check Digit (9th position) does not calculate properly",
            ),
        )
    )
    decoded = decoder.decode("1HGCM82623A004352")
    assert decoded.check_digit_valid is False
    assert decoded.warnings == ["1 - Check Digit (9th position) does not calculate properly"]


def test_decode_without_make_model_year_is_not_decoded() -> None:
    decoder = decoder_returning(
        lambda _r: httpx.Response(
            200,
            json=vpic_result(
                Make="", Model="", ModelYear="", ErrorText="11 - Incorrect Model Year"
            ),
        )
    )
    with pytest.raises(VinNotDecodedError, match="Incorrect Model Year"):
        decoder.decode(VALID_VIN)


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, text="<html>"), httpx.Response(200, json={})],
)
def test_decode_reports_unavailable_service(response: httpx.Response) -> None:
    with pytest.raises(VinDecodeUnavailableError):
        decoder_returning(lambda _r: response).decode(VALID_VIN)


def test_decode_reports_network_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    with pytest.raises(VinDecodeUnavailableError):
        decoder_returning(handler).decode(VALID_VIN)
