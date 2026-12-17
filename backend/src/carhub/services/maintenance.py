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

    overdue = due_on is not None and today >= due_on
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
