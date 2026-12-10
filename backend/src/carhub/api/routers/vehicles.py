"""Public vehicle lookups: recalls and complaint history for a make, model and year."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from carhub.api.deps import get_vin_decoder
from carhub.db import get_session
from carhub.schemas.vehicles import (
    ComplaintSummaryOut,
    DecodedVinOut,
    RecallOut,
    VehicleLookupOut,
    VehicleQuery,
)
from carhub.services import vehicles
from carhub.services.vin import (
    InvalidVinError,
    VinDecoder,
    VinDecodeUnavailableError,
    VinNotDecodedError,
)

router = APIRouter(prefix="/vehicles", tags=["vehicles"])

MIN_YEAR = 1900
MAX_YEAR = 2100


@router.get("/lookup")
def lookup(
    session: Annotated[Session, Depends(get_session)],
    make: Annotated[str, Query(min_length=1, max_length=100, examples=["Honda"])],
    model: Annotated[str, Query(min_length=1, max_length=100, examples=["CR-V"])],
    year: Annotated[int, Query(ge=MIN_YEAR, le=MAX_YEAR, examples=[2017])],
) -> VehicleLookupOut:
    """Recalls (NHTSA and Transport Canada) and complaint history for one vehicle.

    Names are matched loosely: case, spacing and punctuation don't matter (``CR-V`` =
    ``crv``), and known aliases are applied (``Chevy`` = ``Chevrolet``).
    Complaint data covers US vehicles only.
    """
    key = vehicles.resolve_vehicle_key(session, make, model)
    recalls = vehicles.recalls_for(session, key, year)
    summary = vehicles.complaint_summary(session, key, year)
    return VehicleLookupOut(
        vehicle=VehicleQuery(
            make=make.strip(),
            model=model.strip(),
            year=year,
            make_key=key.make_key,
            model_key=key.model_key,
        ),
        recalls=[RecallOut.model_validate(r) for r in recalls],
        complaints=ComplaintSummaryOut.model_validate(summary),
    )


@router.get(
    "/vin/{vin}",
    responses={
        404: {"description": "vPIC couldn't identify the vehicle"},
        422: {"description": "Not a valid VIN"},
        503: {"description": "vPIC is unavailable"},
    },
)
def decode_vin(
    vin: Annotated[str, Path(min_length=1, max_length=32, examples=["1HGCM82633A004352"])],
    session: Annotated[Session, Depends(get_session)],
    decoder: Annotated[VinDecoder, Depends(get_vin_decoder)],
) -> DecodedVinOut:
    """Decode a VIN with NHTSA's vPIC service.

    Returns the make, model and model year, plus the canonical keys this API uses for
    lookups. ``check_digit_valid`` is false for a mistyped North American VIN; vPIC's
    own notes are passed through in ``warnings``.
    """
    try:
        decoded = decoder.decode(vin)
    except InvalidVinError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except VinNotDecodedError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except VinDecodeUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    key = vehicles.resolve_vehicle_key(session, decoded.make, decoded.model)
    return DecodedVinOut(
        vin=decoded.vin,
        make=decoded.make,
        model=decoded.model,
        model_year=decoded.model_year,
        trim=decoded.trim,
        body_class=decoded.body_class,
        vehicle_type=decoded.vehicle_type,
        manufacturer=decoded.manufacturer,
        check_digit_valid=decoded.check_digit_valid,
        warnings=decoded.warnings,
        make_key=key.make_key,
        model_key=key.model_key,
    )
