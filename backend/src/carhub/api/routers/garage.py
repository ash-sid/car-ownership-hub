"""The logged-in user's vehicles and odometer readings."""

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from carhub.api.deps import CurrentUser, Today, get_vin_decoder, latest_entry_date
from carhub.db import get_session
from carhub.models import Recall, Vehicle, VehicleRecallMatch
from carhub.ratelimit import AUTHENTICATED, limit
from carhub.schemas.garage import (
    MatchedRecallOut,
    MatchStatus,
    MatchStatusUpdate,
    OdometerIn,
    OdometerOut,
    RecallRefOut,
    VehicleCommunicationsOut,
    VehicleCreate,
    VehicleOut,
    VehicleRecallsOut,
    VehicleUpdate,
)
from carhub.schemas.vehicles import (
    CommunicationOut,
    ComplaintSpikeOut,
    OtherCommunicationsOut,
    RecallNoticeOut,
    RecallOut,
)
from carhub.services import communications, garage, matching, recall_pairing, spikes
from carhub.services.vehicles import VehicleKey
from carhub.services.vin import (
    InvalidVinError,
    VinDecoder,
    VinDecodeUnavailableError,
    VinNotDecodedError,
)

router = APIRouter(prefix="/garage", tags=["garage"], dependencies=[Depends(limit(AUTHENTICATED))])

DbSession = Annotated[Session, Depends(get_session)]
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such vehicle in your garage"}
}
DUPLICATE_VIN = "This VIN is already in your garage."


def owned_vehicle(vehicle_id: int, user: CurrentUser, session: DbSession) -> Vehicle:
    """Path dependency: the vehicle, if it's the caller's. Others' vehicles are 404."""
    vehicle = garage.get_vehicle(session, user, vehicle_id)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found.")
    return vehicle


OwnedVehicle = Annotated[Vehicle, Depends(owned_vehicle)]


def _vehicle_out(vehicle: Vehicle, counts: matching.RecallCounts | None) -> VehicleOut:
    out = VehicleOut.model_validate(vehicle)
    if counts is not None:
        out.recall_count = counts.total
        out.recalls_needing_attention = counts.needing_attention
    return out


def _with_count(session: Session, vehicle: Vehicle) -> VehicleOut:
    return _vehicle_out(vehicle, matching.recall_counts(session, [vehicle.id]).get(vehicle.id))


def _matched_recall_out(
    recall: Recall, match: VehicleRecallMatch, all_recalls: Sequence[Recall]
) -> MatchedRecallOut:
    """``all_recalls``: every recall matched to the vehicle, to find this one's twin."""
    return MatchedRecallOut(
        **RecallOut.model_validate(recall).model_dump(exclude={"official_url"}),
        matched_at=match.matched_at,
        status=match.status,
        status_set_at=match.status_set_at,
        note=match.note,
        also_published_as=[
            RecallRefOut.model_validate(other)
            for other in all_recalls
            if recall_pairing.same_recall(recall, other)
        ],
    )


@router.get("/vehicles")
def list_vehicles(user: CurrentUser, session: DbSession) -> list[VehicleOut]:
    """Your vehicles, oldest first, each with how many recalls apply to it and how many
    of those still need attention."""
    vehicles = garage.list_vehicles(session, user)
    counts = matching.recall_counts(session, [v.id for v in vehicles])
    return [_vehicle_out(v, counts.get(v.id)) for v in vehicles]


@router.post(
    "/vehicles",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "vPIC couldn't identify the VIN"},
        409: {"description": "You already saved a vehicle with this VIN"},
        503: {"description": "vPIC is unavailable"},
    },
)
def add_vehicle(
    body: VehicleCreate,
    user: CurrentUser,
    session: DbSession,
    decoder: Annotated[VinDecoder, Depends(get_vin_decoder)],
) -> VehicleOut:
    """Add a vehicle by VIN (decoded with vPIC) or by make, model and year.

    The vehicle is matched against every known recall straight away; see
    ``GET /garage/vehicles/{id}/recalls``. If any apply, the owner also gets one
    summary email listing them, and later an email whenever a new recall applies.
    """
    try:
        vehicle = garage.add_vehicle(
            session,
            user,
            decoder=decoder,
            vin=body.vin,
            make=body.make,
            model=body.model,
            year=body.year,
            nickname=body.nickname,
        )
    except InvalidVinError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except VinNotDecodedError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except VinDecodeUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except garage.DuplicateVinError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_VIN) from exc
    session.commit()
    return _with_count(session, vehicle)


@router.get("/vehicles/{vehicle_id}", responses=NOT_FOUND)
def get_vehicle(vehicle: OwnedVehicle, session: DbSession) -> VehicleOut:
    return _with_count(session, vehicle)


@router.get("/vehicles/{vehicle_id}/recalls", responses=NOT_FOUND)
def vehicle_recalls(
    vehicle: OwnedVehicle,
    session: DbSession,
    status_filter: Annotated[
        MatchStatus | None, Query(alias="status", description="Only recalls with this status.")
    ] = None,
) -> VehicleRecallsOut:
    """Recalls (NHTSA and Transport Canada) that apply to this vehicle, newest first.

    Public data says which vehicles a recall covers, not whether a particular car has
    already been repaired: ``notice`` explains this and links to official VIN checks.
    Mark a recall fixed or not applicable with ``PATCH .../recalls/{recall_id}``.
    """
    matched = garage.matched_recalls(session, vehicle)
    all_recalls = [recall for recall, _ in matched]
    return VehicleRecallsOut(
        vehicle_id=vehicle.id,
        notice=RecallNoticeOut.for_make(vehicle.make_key),
        recalls=[
            _matched_recall_out(recall, match, all_recalls)
            for recall, match in matched
            if status_filter is None or match.status == status_filter
        ],
    )


@router.patch(
    "/vehicles/{vehicle_id}/recalls/{recall_id}",
    responses={404: {"description": "No such vehicle, or the recall doesn't apply to it"}},
)
def update_vehicle_recall(
    recall_id: int, body: MatchStatusUpdate, vehicle: OwnedVehicle, session: DbSession
) -> MatchedRecallOut:
    """Record whether a recall still needs attention on this vehicle.

    ``fixed``: the repair was done. ``not_applicable``: the recall doesn't cover this
    car (e.g. the VIN check came back clear). Recalls marked either way no longer
    count as needing attention and aren't emailed about.
    """
    result = garage.update_match(
        session,
        vehicle,
        recall_id,
        status=body.status,
        note=body.note,
        set_note="note" in body.model_fields_set,
    )
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This recall isn't listed for the vehicle.")
    session.commit()
    all_recalls = [recall for recall, _ in garage.matched_recalls(session, vehicle)]
    return _matched_recall_out(*result, all_recalls)


@router.get("/vehicles/{vehicle_id}/complaint-spikes", responses=NOT_FOUND)
def vehicle_complaint_spikes(
    vehicle: OwnedVehicle, session: DbSession, today: Today
) -> list[ComplaintSpikeOut]:
    """Months in the last year when complaints about one system of this model year rose
    well above the year before, newest first. An early warning, not a confirmed defect;
    US complaint data only."""
    recent = spikes.recent_spikes(
        session, vehicle.make_key, vehicle.model_key, vehicle.model_year, today
    )
    return [ComplaintSpikeOut.model_validate(s) for s in recent]


@router.get("/vehicles/{vehicle_id}/communications", responses=NOT_FOUND)
def vehicle_communications(vehicle: OwnedVehicle, session: DbSession) -> VehicleCommunicationsOut:
    """Manufacturer programs (warranty extensions, service campaigns) that may pay for a
    repair on this car, newest first, plus a count of the other bulletins. A program's
    wording decides whether it applies to a given VIN; a dealer can check."""
    programs = communications.programs_for(
        session, VehicleKey(vehicle.make_key, vehicle.model_key), vehicle.model_year
    )
    return VehicleCommunicationsOut(
        free_repairs=[CommunicationOut.from_program(p) for p in programs.free_repairs],
        other_communications=OtherCommunicationsOut.from_view(programs),
    )


@router.patch("/vehicles/{vehicle_id}", responses=NOT_FOUND)
def update_vehicle(body: VehicleUpdate, vehicle: OwnedVehicle, session: DbSession) -> VehicleOut:
    """Change a vehicle's nickname (send null to clear it)."""
    nickname = body.nickname.strip() if body.nickname else ""
    vehicle.nickname = nickname or None
    session.commit()
    return _with_count(session, vehicle)


@router.delete(
    "/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND
)
def delete_vehicle(vehicle: OwnedVehicle, session: DbSession) -> Response:
    """Remove a vehicle and its history from your garage."""
    session.delete(vehicle)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/vehicles/{vehicle_id}/odometer", responses=NOT_FOUND)
def list_odometer(vehicle: OwnedVehicle, session: DbSession) -> list[OdometerOut]:
    """Odometer readings, oldest first."""
    return [OdometerOut.model_validate(r) for r in garage.list_odometer_readings(session, vehicle)]


@router.post(
    "/vehicles/{vehicle_id}/odometer",
    status_code=status.HTTP_201_CREATED,
    responses={**NOT_FOUND, 422: {"description": "Reading in the future or out of order"}},
)
def add_odometer(
    body: OdometerIn, vehicle: OwnedVehicle, session: DbSession, today: Today
) -> OdometerOut:
    """Record an odometer reading in km. Readings must never go backwards in time order."""
    read_on = body.read_on or today
    if read_on > latest_entry_date(today):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "read_on is in the future.")
    try:
        reading = garage.add_odometer_reading(session, vehicle, body.km, read_on)
    except garage.OdometerOrderError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    session.commit()
    return OdometerOut.model_validate(reading)


@router.delete(
    "/vehicles/{vehicle_id}/odometer/{reading_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND,
)
def delete_odometer(reading_id: int, vehicle: OwnedVehicle, session: DbSession) -> Response:
    """Delete a reading, for example one typed with an extra digit that now makes every
    later reading look too low."""
    if not garage.delete_odometer_reading(session, vehicle, reading_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reading not found.")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
