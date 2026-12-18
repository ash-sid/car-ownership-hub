"""VIN validation and decoding through NHTSA's vPIC API (no key required)."""

import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass

import httpx

from carhub.cache import get_cache
from carhub.config import get_settings

# 17 characters; I, O and Q are never used because they look like 1 and 0.
_VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")

_TRANSLITERATION = {
    **{str(d): d for d in range(10)},
    **dict(zip("ABCDEFGH", range(1, 9), strict=True)),
    **dict(zip("JKLMN", range(1, 6), strict=True)),
    "P": 7,
    "R": 9,
    **dict(zip("STUVWXYZ", range(2, 10), strict=True)),
}
_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)

VIN_CACHE_SECONDS = 24 * 60 * 60

# vPIC error code meaning "decoded cleanly".
_CLEAN = "0"


class InvalidVinError(ValueError):
    """The string can't be a VIN (wrong length or characters)."""


class VinDecodeUnavailableError(Exception):
    """vPIC couldn't be reached or returned an unusable response."""


class VinNotDecodedError(Exception):
    """vPIC answered but couldn't identify the vehicle's make, model and year."""


@dataclass(frozen=True, slots=True)
class DecodedVin:
    vin: str
    make: str
    model: str
    model_year: int
    trim: str | None
    body_class: str | None
    vehicle_type: str | None
    manufacturer: str | None
    check_digit_valid: bool
    warnings: list[str]


def normalize_vin(vin: str) -> str:
    """Upper-case and validate a VIN's format. Raises :class:`InvalidVinError`."""
    candidate = vin.strip().upper()
    if not _VIN_PATTERN.fullmatch(candidate):
        raise InvalidVinError("A VIN is 17 letters and digits, without I, O or Q.")
    return candidate


def check_digit_valid(vin: str) -> bool:
    """Whether position 9 matches the North American check-digit calculation.

    Vehicles built for the US and Canadian markets always carry a valid check digit;
    VINs from other markets may not use one.
    """
    total = sum(_TRANSLITERATION[c] * w for c, w in zip(vin, _WEIGHTS, strict=True))
    remainder = total % 11
    expected = "X" if remainder == 10 else str(remainder)
    return vin[8] == expected


def _blank_to_none(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _warnings(error_text: str | None) -> Iterator[str]:
    if not error_text:
        return
    for part in error_text.split(";"):
        message = part.strip()
        if message and not message.startswith(f"{_CLEAN} -"):
            yield message


class VinDecoder:
    """Thin client for vPIC's ``DecodeVinValues`` endpoint."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        settings = get_settings()
        self._client = client or httpx.Client(
            base_url=settings.vpic_base_url, timeout=settings.vpic_timeout_seconds
        )

    def close(self) -> None:
        self._client.close()

    def decode(self, vin: str) -> DecodedVin:
        vin = normalize_vin(vin)
        # A VIN's decoding doesn't change, so it is cached for a day. Failures aren't
        # cached: vPIC may recover, or learn the VIN.
        cache = get_cache()
        cached = cache.get_json(f"vin:{vin}")
        if cached is not None:
            return DecodedVin(**cached)
        decoded = self._decode_uncached(vin)
        cache.set_json(f"vin:{vin}", asdict(decoded), VIN_CACHE_SECONDS)
        return decoded

    def _decode_uncached(self, vin: str) -> DecodedVin:
        try:
            response = self._client.get(
                f"/vehicles/DecodeVinValues/{vin}", params={"format": "json"}
            )
            response.raise_for_status()
            result = response.json()["Results"][0]
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            raise VinDecodeUnavailableError("The VIN decoding service is unavailable.") from exc

        make = _blank_to_none(result.get("Make"))
        model = _blank_to_none(result.get("Model"))
        year_text = _blank_to_none(result.get("ModelYear"))
        if make is None or model is None or year_text is None or not year_text.isdigit():
            details = "; ".join(_warnings(_blank_to_none(result.get("ErrorText"))))
            raise VinNotDecodedError(
                "Couldn't identify the vehicle from this VIN." + (f" {details}" if details else "")
            )

        return DecodedVin(
            vin=vin,
            make=make,
            model=model,
            model_year=int(year_text),
            trim=_blank_to_none(result.get("Trim")),
            body_class=_blank_to_none(result.get("BodyClass")),
            vehicle_type=_blank_to_none(result.get("VehicleType")),
            manufacturer=_blank_to_none(result.get("Manufacturer")),
            check_digit_valid=check_digit_valid(vin),
            warnings=list(_warnings(_blank_to_none(result.get("ErrorText")))),
        )
