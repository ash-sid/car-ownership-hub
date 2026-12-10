"""The logged-in user's vehicles and odometer readings."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from carhub.api.deps import CurrentUser, get_vin_decoder
from carhub.db import get_session
from carhub.models import Vehicle
from carhub.schemas.garage import (
    MatchedRecallOut,
    OdometerIn,
    OdometerOut,
    VehicleCreate,
    VehicleOut,
    VehicleUpdate,
)
from carhub.schemas.vehicles import RecallOut
from carhub.services import garage, matching
from carhub.services.vin import (
    InvalidVinError,
    VinDecoder,
    VinDecodeUnavailableError,
    VinNotDecodedError,
)

router = APIRouter(prefix="/garage", tags=["garage"])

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


def _vehicle_out(vehicle: Vehicle, recall_count: int) -> VehicleOut:
    out = VehicleOut.model_validate(vehicle)
    out.recall_count = recall_count
    return out


def _with_count(session: Session, vehicle: Vehicle) -> VehicleOut:
    return _vehicle_out(vehicle, matching.recall_counts(session, [vehicle.id]).get(vehicle.id, 0))


@router.get("/vehicles")
def list_vehicles(user: CurrentUser, session: DbSession) -> list[VehicleOut]:
    """Your vehicles, oldest first, each with the number of recalls that apply to it."""
    vehicles = garage.list_vehicles(session, user)
    counts = matching.recall_counts(session, [v.id for v in vehicles])
    return [_vehicle_out(v, counts.get(v.id, 0)) for v in vehicles]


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
    ``GET /garage/vehicles/{id}/recalls``.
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
def vehicle_recalls(vehicle: OwnedVehicle, session: DbSession) -> list[MatchedRecallOut]:
    """Recalls (NHTSA and Transport Canada) that apply to this vehicle, newest first.

    Public data says which vehicles a recall covers, not whether a particular car has
    already been repaired: check with a dealer using the VIN.
    """
    return [
        MatchedRecallOut(**RecallOut.model_validate(recall).model_dump(), matched_at=matched_at)
        for recall, matched_at in garage.matched_recalls(session, vehicle)
    ]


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
def add_odometer(body: OdometerIn, vehicle: OwnedVehicle, session: DbSession) -> OdometerOut:
    """Record an odometer reading in km. Readings must never go backwards in time order."""
    read_on = body.read_on or date.today()
    if read_on > date.today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "read_on is in the future.")
    try:
        reading = garage.add_odometer_reading(session, vehicle, body.km, read_on)
    except garage.OdometerOrderError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    session.commit()
    return OdometerOut.model_validate(reading)
