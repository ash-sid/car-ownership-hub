"""Public vehicle lookups: recalls and complaint history for a make, model and year."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from carhub.api.deps import Today, get_vin_decoder
from carhub.cache import get_cache
from carhub.db import get_session
from carhub.ratelimit import LOOKUP, VIN, limit
from carhub.schemas.vehicles import (
    CommunicationOut,
    ComplaintSpikeOut,
    ComplaintSummaryOut,
    DecodedVinOut,
    OtherCommunicationsOut,
    RecallNoticeOut,
    RecallOut,
    VehicleLookupOut,
    VehicleQuery,
    VinRecallsOut,
)
from carhub.services import communications, spikes, vehicles
from carhub.services.vin import (
    DecodedVin,
    InvalidVinError,
    VinDecoder,
    VinDecodeUnavailableError,
    VinNotDecodedError,
)

router = APIRouter(prefix="/vehicles", tags=["vehicles"])

MIN_YEAR = 1900
MAX_YEAR = 2100
LOOKUP_CACHE_SECONDS = 600


@router.get("/lookup", dependencies=[Depends(limit(LOOKUP))])
def lookup(
    session: Annotated[Session, Depends(get_session)],
    make: Annotated[str, Query(min_length=1, max_length=100, examples=["Honda"])],
    model: Annotated[str, Query(min_length=1, max_length=100, examples=["CR-V"])],
    year: Annotated[int, Query(ge=MIN_YEAR, le=MAX_YEAR, examples=[2017])],
    today: Today,
) -> VehicleLookupOut:
    """Recalls (NHTSA and Transport Canada) and complaint history for one vehicle.

    Names are matched loosely: case, spacing and punctuation don't matter (``CR-V`` =
    ``crv``), and known aliases are applied (``Chevy`` = ``Chevrolet``).
    Complaint data covers US vehicles only. ``complaint_spikes`` lists months when
    complaints about one system rose well above the year before: an early warning,
    not a confirmed defect.
    """
    key = vehicles.resolve_vehicle_key(session, make, model)
    query = VehicleQuery(
        make=make.strip(),
        model=model.strip(),
        year=year,
        make_key=key.make_key,
        model_key=key.model_key,
    )
    # Cached by canonical keys, so spellings of one vehicle share an entry. Only the data
    # is cached; the response still echoes the names the caller sent. The version in the
    # key changes whenever data changes (see Cache.bump_version).
    cache = get_cache()
    cache_key = f"lookup:v{cache.version()}:{key.make_key}:{key.model_key}:{year}"
    cached = cache.get_json(cache_key)
    notice = RecallNoticeOut.for_make(key.make_key)
    if cached is not None:
        return VehicleLookupOut(vehicle=query, notice=notice, **cached)

    recalls = vehicles.recalls_for(session, key, year)
    summary = vehicles.complaint_summary(session, key, year)
    recent = spikes.recent_spikes(session, key.make_key, key.model_key, year, today)
    programs = communications.programs_for(session, key, year)
    result = VehicleLookupOut(
        vehicle=query,
        recalls=[RecallOut.model_validate(r) for r in recalls],
        complaints=ComplaintSummaryOut.model_validate(summary),
        complaint_spikes=[ComplaintSpikeOut.model_validate(s) for s in recent],
        notice=notice,
        free_repairs=[CommunicationOut.from_program(p) for p in programs.free_repairs],
        other_communications=OtherCommunicationsOut.from_view(programs),
    )
    cache.set_json(
        cache_key,
        result.model_dump(mode="json", exclude={"vehicle", "notice"}),
        LOOKUP_CACHE_SECONDS,
    )
    return result


DbSession = Annotated[Session, Depends(get_session)]
Decoder = Annotated[VinDecoder, Depends(get_vin_decoder)]
VinPath = Annotated[str, Path(min_length=1, max_length=32, examples=["1HGCM82633A004352"])]
VIN_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"description": "vPIC couldn't identify the vehicle"},
    422: {"description": "Not a valid VIN"},
    503: {"description": "vPIC is unavailable"},
}


def _decode(decoder: VinDecoder, vin: str) -> DecodedVin:
    try:
        return decoder.decode(vin)
    except InvalidVinError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except VinNotDecodedError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except VinDecodeUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


def _decoded_out(session: Session, decoded: DecodedVin) -> DecodedVinOut:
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


@router.get("/vin/{vin}", responses=VIN_RESPONSES, dependencies=[Depends(limit(VIN))])
def decode_vin(vin: VinPath, session: DbSession, decoder: Decoder) -> DecodedVinOut:
    """Decode a VIN with NHTSA's vPIC service.

    Returns the make, model and model year, plus the canonical keys this API uses for
    lookups. ``check_digit_valid`` is false for a mistyped North American VIN; vPIC's
    own notes are passed through in ``warnings``.
    """
    return _decoded_out(session, _decode(decoder, vin))


@router.get("/vin/{vin}/recalls", responses=VIN_RESPONSES, dependencies=[Depends(limit(VIN))])
def vin_recalls(vin: VinPath, session: DbSession, decoder: Decoder) -> VinRecallsOut:
    """Recalls that may apply to the vehicle with this VIN. No account needed.

    The VIN is decoded with vPIC, then recalls are looked up by make, model and model
    year, as for ``/vehicles/lookup``. Public data can't tell whether this car was
    already repaired, or whether it was in the part of a model year a recall covers:
    ``notice`` says how to check the VIN with official sources.
    """
    vehicle = _decoded_out(session, _decode(decoder, vin))
    key = vehicles.VehicleKey(make_key=vehicle.make_key, model_key=vehicle.model_key)
    recalls = vehicles.recalls_for(session, key, vehicle.model_year)
    programs = communications.programs_for(session, key, vehicle.model_year)
    return VinRecallsOut(
        vehicle=vehicle,
        recalls=[RecallOut.model_validate(r) for r in recalls],
        notice=RecallNoticeOut.for_make(vehicle.make_key),
        free_repairs=[CommunicationOut.from_program(p) for p in programs.free_repairs],
        other_communications=OtherCommunicationsOut.from_view(programs),
    )
