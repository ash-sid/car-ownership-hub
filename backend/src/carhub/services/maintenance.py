"""Service history and when each service is next due.

The odometer between readings is estimated from the recent rate of driving: the latest
reading plus the average km/day times the days since it. A service is due at whichever
of its limits (km or months since it was last done) comes first.
"""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from carhub.models import (
    MaintenanceLog,
    OdometerReading,
    ServiceInterval,
    ServiceReminder,
    Vehicle,
)
from carhub.naming import name_key
from carhub.services import garage

DUE_SOON_DAYS = 14
DUE_SOON_KM = 1_000
# The rate comes from the last year of readings: recent enough to follow changes in
# how the car is driven, long enough to smooth out a road trip.
ESTIMATE_WINDOW_DAYS = 365
# Readings only a few days apart give a rate too noisy to project months ahead.
MIN_ESTIMATE_SPAN_DAYS = 14


def add_months(day: date, months: int) -> date:
    """``day`` moved ``months`` later, clamped to the end of a shorter month."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True, slots=True)
class OdometerEstimate:
    """The odometer estimated for ``as_of``. ``km_per_day`` is None when the readings
    don't support a rate; ``km`` is then the latest reading."""

    km: int
    as_of: date
    km_per_day: float | None
    last_reading_on: date


def estimate_odometer(readings: Sequence[tuple[date, int]], today: date) -> OdometerEstimate | None:
    """Estimate today's odometer from ``(date, km)`` readings sorted by date.

    The rate uses the readings of the last :data:`ESTIMATE_WINDOW_DAYS`, or the two
    most recent if fewer than two fall in that window, and needs them to span at
    least :data:`MIN_ESTIMATE_SPAN_DAYS`.
    """
    if not readings:
        return None
    last_on, last_km = readings[-1]
    window_start = today - timedelta(days=ESTIMATE_WINDOW_DAYS)
    used = [r for r in readings if r[0] >= window_start]
    if len(used) < 2:
        used = list(readings[-2:])
    first_on, first_km = used[0]
    span = (last_on - first_on).days
    if span < MIN_ESTIMATE_SPAN_DAYS:
        return OdometerEstimate(last_km, today, None, last_on)
    rate = (last_km - first_km) / span
    days_since = max((today - last_on).days, 0)
    return OdometerEstimate(round(last_km + rate * days_since), today, rate, last_on)


class IntervalStatus(StrEnum):
    OK = "ok"
    DUE_SOON = "due_soon"
    OVERDUE = "overdue"
    NO_HISTORY = "no_history"  # never logged, so there's nothing to count from
    NEEDS_KM = "needs_km"  # km limit only, and the km of the last service isn't known


@dataclass(frozen=True, slots=True)
class IntervalDue:
    status: IntervalStatus
    due_on: date | None
    due_km: int | None


def interval_due(
    *,
    every_km: int | None,
    every_months: int | None,
    last_done_on: date | None,
    last_done_km: int | None,
    estimate: OdometerEstimate | None,
    today: date,
) -> IntervalDue:
    """When a service is next due, counted from when it was last done.

    The km limit needs the km of the last service; checking it also needs an
    odometer estimate. Without either, only the month limit applies.
    """
    if last_done_on is None:
        return IntervalDue(IntervalStatus.NO_HISTORY, None, None)
    due_on = add_months(last_done_on, every_months) if every_months is not None else None
    due_km = last_done_km + every_km if every_km is not None and last_done_km is not None else None

    if every_months is None and due_km is None:
        # A km-only limit that can't be counted: without the km of the last service
        # there is nothing to compare, and "ok" would claim more than we know.
        return IntervalDue(IntervalStatus.NEEDS_KM, None, None)

    overdue = due_on is not None and today > due_on
    soon = due_on is not None and today >= due_on - timedelta(days=DUE_SOON_DAYS)
    if due_km is not None and estimate is not None:
        overdue = overdue or estimate.km >= due_km
        soon = soon or estimate.km >= due_km - DUE_SOON_KM
    if overdue:
        status = IntervalStatus.OVERDUE
    elif soon:
        status = IntervalStatus.DUE_SOON
    else:
        status = IntervalStatus.OK
    return IntervalDue(status, due_on, due_km)


class DuplicateIntervalError(Exception):
    """The vehicle already has an interval for this service."""


class NoLimitError(ValueError):
    """An interval would be left with neither a km nor a month limit."""


def service_type_label(service_type: str) -> str:
    """Display name of a service type: ``cabin_air_filter`` → ``Cabin air filter``."""
    return service_type.replace("_", " ").capitalize()


def label_key(label: str | None) -> str:
    """Matching key of an ``other`` label; empty for the fixed types.

    Labels in Latin letters use :func:`name_key` (so "Café" and "CAFE" match). A label
    that name_key would strip down to nothing or to part of itself, such as one written
    in another script, keys on its own letters and digits, so two different labels never
    share an empty key.
    """
    if not label:
        return ""
    ascii_key = name_key(label)
    own = "".join(c for c in label.casefold() if c.isalnum())
    return ascii_key if len(ascii_key) >= len(own) else own


def add_service_log(
    session: Session,
    vehicle: Vehicle,
    *,
    service_type: str,
    label: str | None,
    serviced_on: date,
    km: int | None,
    notes: str | None,
) -> MaintenanceLog:
    """Log a service. With ``km``, also records that odometer reading for the day,
    unless the same reading is already there.

    Raises :class:`garage.OdometerOrderError` (nothing is saved) if ``km`` contradicts
    the readings before or after that day.
    """
    if km is not None:
        recorded = session.scalar(
            select(OdometerReading.id).where(
                OdometerReading.vehicle_id == vehicle.id,
                OdometerReading.read_on == serviced_on,
                OdometerReading.km == km,
            )
        )
        if recorded is None:
            garage.add_odometer_reading(session, vehicle, km, serviced_on)
    log = MaintenanceLog(
        vehicle_id=vehicle.id,
        service_type=service_type,
        label=label,
        label_key=label_key(label),
        serviced_on=serviced_on,
        km=km,
        notes=notes,
    )
    session.add(log)
    session.flush()
    return log


def list_service_logs(session: Session, vehicle: Vehicle) -> list[MaintenanceLog]:
    """The vehicle's service history, newest first."""
    return list(
        session.scalars(
            select(MaintenanceLog)
            .where(MaintenanceLog.vehicle_id == vehicle.id)
            .order_by(MaintenanceLog.serviced_on.desc(), MaintenanceLog.id.desc())
        )
    )


def get_service_log(session: Session, vehicle: Vehicle, log_id: int) -> MaintenanceLog | None:
    return session.scalar(
        select(MaintenanceLog).where(
            MaintenanceLog.id == log_id, MaintenanceLog.vehicle_id == vehicle.id
        )
    )


def last_service(
    session: Session, vehicle_id: int, service_type: str, key: str
) -> MaintenanceLog | None:
    """The most recent log of this service (latest date, then latest entered)."""
    return session.scalar(
        select(MaintenanceLog)
        .where(
            MaintenanceLog.vehicle_id == vehicle_id,
            MaintenanceLog.service_type == service_type,
            MaintenanceLog.label_key == key,
        )
        .order_by(MaintenanceLog.serviced_on.desc(), MaintenanceLog.id.desc())
        .limit(1)
    )


def add_interval(
    session: Session,
    vehicle: Vehicle,
    *,
    service_type: str,
    label: str | None,
    every_km: int | None,
    every_months: int | None,
) -> ServiceInterval:
    """Add an interval. Raises :class:`DuplicateIntervalError` if this service
    (same type, or same ``other`` label) already has one."""
    key = label_key(label)
    exists = session.scalar(
        select(ServiceInterval.id).where(
            ServiceInterval.vehicle_id == vehicle.id,
            ServiceInterval.service_type == service_type,
            ServiceInterval.label_key == key,
        )
    )
    if exists is not None:
        raise DuplicateIntervalError("This service already has an interval.")
    interval = ServiceInterval(
        vehicle_id=vehicle.id,
        service_type=service_type,
        label=label,
        label_key=key,
        every_km=every_km,
        every_months=every_months,
    )
    session.add(interval)
    session.flush()
    return interval


def list_intervals(session: Session, vehicle: Vehicle) -> list[ServiceInterval]:
    return list(
        session.scalars(
            select(ServiceInterval)
            .where(ServiceInterval.vehicle_id == vehicle.id)
            .order_by(ServiceInterval.id)
        )
    )


def get_interval(session: Session, vehicle: Vehicle, interval_id: int) -> ServiceInterval | None:
    return session.scalar(
        select(ServiceInterval).where(
            ServiceInterval.id == interval_id, ServiceInterval.vehicle_id == vehicle.id
        )
    )


def update_interval_limits(
    session: Session,
    vehicle: Vehicle,
    interval: ServiceInterval,
    changes: dict[str, int | None],
    today: date,
) -> None:
    """Apply ``every_km`` / ``every_months`` changes; at least one limit must remain.

    If the new limits mean the service is no longer due, the current cycle's reminder
    is dropped, so the owner is reminded again when the new limit comes due.
    """
    every_km = changes.get("every_km", interval.every_km)
    every_months = changes.get("every_months", interval.every_months)
    if every_km is None and every_months is None:
        raise NoLimitError("An interval needs every_km, every_months or both.")
    interval.every_km, interval.every_months = every_km, every_months
    session.flush()
    state = next(
        s for s in maintenance_status(session, vehicle, today).intervals if s.interval is interval
    )
    if state.last is not None and state.due.status not in (
        IntervalStatus.DUE_SOON,
        IntervalStatus.OVERDUE,
    ):
        session.execute(
            delete(ServiceReminder).where(
                ServiceReminder.interval_id == interval.id,
                ServiceReminder.last_log_id == state.last.id,
            )
        )


@dataclass(frozen=True, slots=True)
class IntervalState:
    interval: ServiceInterval
    last: MaintenanceLog | None
    due: IntervalDue


@dataclass(frozen=True, slots=True)
class MaintenanceStatus:
    estimate: OdometerEstimate | None
    intervals: list[IntervalState]


def _km_at_service(log: MaintenanceLog, readings: Sequence[tuple[date, int]]) -> int | None:
    """The km of a service: as logged, or else the latest odometer reading on or before
    that day, so a km limit still works when the service was logged without km."""
    if log.km is not None:
        return log.km
    before = [km for on, km in readings if on <= log.serviced_on]
    return max(before) if before else None


def maintenance_status(session: Session, vehicle: Vehicle, today: date) -> MaintenanceStatus:
    """The estimated odometer and where each of the vehicle's intervals stands."""
    readings = [(r.read_on, r.km) for r in garage.list_odometer_readings(session, vehicle)]
    estimate = estimate_odometer(readings, today)
    states = []
    for interval in list_intervals(session, vehicle):
        last = last_service(session, vehicle.id, interval.service_type, interval.label_key)
        due = interval_due(
            every_km=interval.every_km,
            every_months=interval.every_months,
            last_done_on=last.serviced_on if last else None,
            last_done_km=_km_at_service(last, readings) if last else None,
            estimate=estimate,
            today=today,
        )
        states.append(IntervalState(interval, last, due))
    return MaintenanceStatus(estimate, states)
