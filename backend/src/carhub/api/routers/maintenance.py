"""Service history, service intervals and what's due, for the logged-in user's vehicles."""

from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from carhub.api.deps import CurrentUser, Today, latest_entry_date
from carhub.api.routers.garage import NOT_FOUND, OwnedVehicle
from carhub.db import get_session
from carhub.models import MaintenanceLog, ServiceInterval
from carhub.ratelimit import AUTHENTICATED, limit
from carhub.schemas.maintenance import (
    EstimatedKmOut,
    IntervalIn,
    IntervalOut,
    IntervalStatusOut,
    IntervalUpdate,
    MaintenanceOut,
    ServiceLogIn,
    ServiceLogOut,
    ServiceType,
    ServiceTypeOut,
)
from carhub.services import garage, maintenance

router = APIRouter(
    prefix="/garage", tags=["maintenance"], dependencies=[Depends(limit(AUTHENTICATED))]
)

DbSession = Annotated[Session, Depends(get_session)]
LOG_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such vehicle or service record"}
}
INTERVAL_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "No such vehicle or interval"}
}


@router.get("/service-types")
def service_types(_user: CurrentUser) -> list[ServiceTypeOut]:
    """The services you can log and set intervals for. Use ``other`` with a label for
    anything else."""
    return [
        ServiceTypeOut(value=t, label=maintenance.service_type_label(t))
        for t in get_args(ServiceType)
    ]


def _owned_log(log_id: int, vehicle: OwnedVehicle, session: DbSession) -> MaintenanceLog:
    log = maintenance.get_service_log(session, vehicle, log_id)
    if log is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service record not found.")
    return log


def _owned_interval(interval_id: int, vehicle: OwnedVehicle, session: DbSession) -> ServiceInterval:
    interval = maintenance.get_interval(session, vehicle, interval_id)
    if interval is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interval not found.")
    return interval


@router.get("/vehicles/{vehicle_id}/services", responses=NOT_FOUND)
def list_services(vehicle: OwnedVehicle, session: DbSession) -> list[ServiceLogOut]:
    """Service history, newest first."""
    return [
        ServiceLogOut.model_validate(log) for log in maintenance.list_service_logs(session, vehicle)
    ]


@router.post(
    "/vehicles/{vehicle_id}/services",
    status_code=status.HTTP_201_CREATED,
    responses={**NOT_FOUND, 422: {"description": "Date in the future or km out of order"}},
)
def log_service(
    body: ServiceLogIn, vehicle: OwnedVehicle, session: DbSession, today: Today
) -> ServiceLogOut:
    """Log a service. A km value is also recorded as an odometer reading for that day,
    so it must fit between the readings before and after it."""
    serviced_on = body.serviced_on or today
    if serviced_on > latest_entry_date(today):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "serviced_on is in the future.")
    try:
        log = maintenance.add_service_log(
            session,
            vehicle,
            service_type=body.service_type,
            label=body.label,
            serviced_on=serviced_on,
            km=body.km,
            notes=body.notes.strip() or None if body.notes else None,
        )
    except garage.OdometerOrderError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    session.commit()
    return ServiceLogOut.model_validate(log)


@router.delete(
    "/vehicles/{vehicle_id}/services/{log_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=LOG_NOT_FOUND,
)
def delete_service(
    log: Annotated[MaintenanceLog, Depends(_owned_log)], session: DbSession
) -> Response:
    """Delete a service record. Its odometer reading, if any, is kept."""
    session.delete(log)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/vehicles/{vehicle_id}/intervals", responses=NOT_FOUND)
def list_intervals(vehicle: OwnedVehicle, session: DbSession) -> list[IntervalOut]:
    return [IntervalOut.model_validate(i) for i in maintenance.list_intervals(session, vehicle)]


@router.post(
    "/vehicles/{vehicle_id}/intervals",
    status_code=status.HTTP_201_CREATED,
    responses={
        **NOT_FOUND,
        409: {"description": "This service already has an interval"},
        422: {"description": "No limit given, or last_done_km out of order"},
    },
)
def add_interval(
    body: IntervalIn, vehicle: OwnedVehicle, session: DbSession, today: Today
) -> IntervalOut:
    """Set how often a service is due: every N km, every M months, or whichever comes
    first. Give ``last_done_on`` (and ``last_done_km``) to log when it was last done."""
    try:
        interval = maintenance.add_interval(
            session,
            vehicle,
            service_type=body.service_type,
            label=body.label,
            every_km=body.every_km,
            every_months=body.every_months,
        )
    except maintenance.DuplicateIntervalError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if body.last_done_on is not None:
        if body.last_done_on > latest_entry_date(today):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "last_done_on is in the future."
            )
        try:
            maintenance.add_service_log(
                session,
                vehicle,
                service_type=body.service_type,
                label=body.label,
                serviced_on=body.last_done_on,
                km=body.last_done_km,
                notes=None,
            )
        except garage.OdometerOrderError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    session.commit()
    return IntervalOut.model_validate(interval)


@router.patch("/vehicles/{vehicle_id}/intervals/{interval_id}", responses=INTERVAL_NOT_FOUND)
def update_interval(
    body: IntervalUpdate,
    vehicle: OwnedVehicle,
    interval: Annotated[ServiceInterval, Depends(_owned_interval)],
    session: DbSession,
    today: Today,
) -> IntervalOut:
    """Change an interval's limits. Fields left out are unchanged; null removes a limit."""
    try:
        maintenance.update_interval_limits(
            session, vehicle, interval, body.model_dump(exclude_unset=True), today
        )
    except maintenance.NoLimitError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    session.commit()
    return IntervalOut.model_validate(interval)


@router.delete(
    "/vehicles/{vehicle_id}/intervals/{interval_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=INTERVAL_NOT_FOUND,
)
def delete_interval(
    interval: Annotated[ServiceInterval, Depends(_owned_interval)], session: DbSession
) -> Response:
    """Stop tracking a service. Its service history is kept."""
    session.delete(interval)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/vehicles/{vehicle_id}/maintenance", responses=NOT_FOUND)
def maintenance_status(vehicle: OwnedVehicle, session: DbSession, today: Today) -> MaintenanceOut:
    """Estimated odometer and, for each interval, when the service is next due.

    The estimate is the latest reading plus your average daily driving over the last
    year of readings. ``status`` is ``due_soon`` within 14 days or 1,000 km of a limit,
    ``no_history`` until the service has been logged once, and ``needs_km`` for a km-only
    interval whose last service has no odometer reading to count from.
    """
    result = maintenance.maintenance_status(session, vehicle, today)
    estimate = result.estimate
    return MaintenanceOut(
        estimated_km=(
            EstimatedKmOut(km=estimate.km, as_of=estimate.as_of, km_per_day=estimate.km_per_day)
            if estimate
            else None
        ),
        intervals=[
            IntervalStatusOut(
                id=s.interval.id,
                service_type=s.interval.service_type,
                label=s.interval.label,
                every_km=s.interval.every_km,
                every_months=s.interval.every_months,
                last_done_on=s.last.serviced_on if s.last else None,
                last_done_km=s.last.km if s.last else None,
                due_on=s.due.due_on,
                due_km=s.due.due_km,
                status=s.due.status.value,
            )
            for s in result.intervals
        ],
    )
