"""A user's garage: their vehicles and odometer readings."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from carhub.models import OdometerReading, Recall, User, Vehicle, VehicleRecallMatch
from carhub.naming import clean_name, name_key
from carhub.services import matching, notifications
from carhub.services.vehicles import resolve_vehicle_key
from carhub.services.vin import VinDecoder, normalize_vin


class DuplicateVinError(Exception):
    """The user already has a vehicle with this VIN."""


class OdometerOrderError(ValueError):
    """A reading would make the odometer go backwards."""


def add_vehicle(
    session: Session,
    user: User,
    *,
    decoder: VinDecoder,
    vin: str | None = None,
    make: str | None = None,
    model: str | None = None,
    year: int | None = None,
    nickname: str | None = None,
) -> Vehicle:
    """Save a vehicle to ``user``'s garage.

    Give either a VIN, or a make, model and year. If all three are given they're used
    as-is (the VIN, if any, is still validated and stored); otherwise the VIN is
    decoded with vPIC. Decoder errors propagate to the caller.
    """
    normalized_vin = normalize_vin(vin) if vin else None
    if make and model and year:
        display_make, display_model, model_year = make, model, year
    elif normalized_vin:
        decoded = decoder.decode(normalized_vin)
        display_make, display_model, model_year = decoded.make, decoded.model, decoded.model_year
    else:
        raise ValueError("Give a VIN, or a make, model and year.")

    display_make, display_model = clean_name(display_make), clean_name(display_model)
    key = resolve_vehicle_key(session, display_make, display_model)
    vehicle = Vehicle(
        user_id=user.id,
        vin=normalized_vin,
        make=display_make,
        model=display_model,
        raw_make_key=name_key(display_make),
        raw_model_key=name_key(display_model),
        make_key=key.make_key,
        model_key=key.model_key,
        model_year=model_year,
        nickname=nickname.strip() if nickname and nickname.strip() else None,
    )
    session.add(vehicle)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise DuplicateVinError(normalized_vin) from exc
    # One summary email of the recalls already listed for it (sent by the worker).
    notifications.enqueue_recall_alerts(
        session,
        matching.match(session, vehicle_ids=[vehicle.id]),
        notifications.AlertReason.VEHICLE_ADDED,
    )
    return vehicle


def list_vehicles(session: Session, user: User) -> list[Vehicle]:
    return list(
        session.scalars(select(Vehicle).where(Vehicle.user_id == user.id).order_by(Vehicle.id))
    )


def get_vehicle(session: Session, user: User, vehicle_id: int) -> Vehicle | None:
    """The vehicle if it exists and belongs to ``user``; None otherwise."""
    return session.scalar(
        select(Vehicle).where(Vehicle.id == vehicle_id, Vehicle.user_id == user.id)
    )


def add_odometer_reading(
    session: Session, vehicle: Vehicle, km: int, read_on: date
) -> OdometerReading:
    """Record a reading, refusing one that's lower than an earlier reading or higher
    than a later one (odometers only count up)."""
    highest_before = session.scalar(
        select(func.max(OdometerReading.km)).where(
            OdometerReading.vehicle_id == vehicle.id, OdometerReading.read_on <= read_on
        )
    )
    lowest_after = session.scalar(
        select(func.min(OdometerReading.km)).where(
            OdometerReading.vehicle_id == vehicle.id, OdometerReading.read_on > read_on
        )
    )
    if highest_before is not None and km < highest_before:
        raise OdometerOrderError(f"{km} km is less than an earlier reading of {highest_before} km.")
    if lowest_after is not None and km > lowest_after:
        raise OdometerOrderError(f"{km} km is more than a later reading of {lowest_after} km.")
    reading = OdometerReading(vehicle_id=vehicle.id, km=km, read_on=read_on)
    session.add(reading)
    session.flush()
    return reading


def delete_odometer_reading(session: Session, vehicle: Vehicle, reading_id: int) -> bool:
    """Delete one of the vehicle's readings. False if it has no such reading."""
    reading = session.scalar(
        select(OdometerReading).where(
            OdometerReading.id == reading_id, OdometerReading.vehicle_id == vehicle.id
        )
    )
    if reading is None:
        return False
    session.delete(reading)
    session.flush()
    return True


def matched_recalls(
    session: Session, vehicle: Vehicle, status: str | None = None
) -> list[tuple[Recall, VehicleRecallMatch]]:
    """Recalls matched to this vehicle, with their match, newest recall first.

    ``status`` limits the list to matches with that status.
    """
    query = (
        select(Recall, VehicleRecallMatch)
        .join(VehicleRecallMatch, VehicleRecallMatch.recall_id == Recall.id)
        .where(VehicleRecallMatch.vehicle_id == vehicle.id, Recall.retired_at.is_(None))
        .order_by(Recall.recall_date.desc().nulls_last(), Recall.source, Recall.id)
    )
    if status is not None:
        query = query.where(VehicleRecallMatch.status == status)
    return [(recall, match) for recall, match in session.execute(query).all()]


def update_match(
    session: Session,
    vehicle: Vehicle,
    recall_id: int,
    *,
    status: str | None = None,
    note: str | None = None,
    set_note: bool = False,
) -> tuple[Recall, VehicleRecallMatch] | None:
    """Set the owner's status (unless None) and note (if ``set_note``) on one matched
    recall.

    ``status_set_at`` changes only when the status does. A blank note is stored as
    null. Returns None if the recall isn't matched to this vehicle.
    """
    row = session.execute(
        select(Recall, VehicleRecallMatch)
        .join(VehicleRecallMatch, VehicleRecallMatch.recall_id == Recall.id)
        .where(
            VehicleRecallMatch.vehicle_id == vehicle.id,
            Recall.id == recall_id,
            Recall.retired_at.is_(None),
        )
        .with_for_update(of=VehicleRecallMatch)
    ).one_or_none()
    if row is None:
        return None
    recall, match = row
    if status is not None and status != match.status:
        match.status = status
        match.status_set_at = func.now()
    if set_note:
        match.note = (note or "").strip() or None
    session.flush()
    session.refresh(match)
    return recall, match


def list_odometer_readings(session: Session, vehicle: Vehicle) -> list[OdometerReading]:
    return list(
        session.scalars(
            select(OdometerReading)
            .where(OdometerReading.vehicle_id == vehicle.id)
            .order_by(OdometerReading.read_on, OdometerReading.id)
        )
    )
