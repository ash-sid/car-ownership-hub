"""When services are due: odometer estimates and interval limits."""

from datetime import date

import pytest

from carhub.services.maintenance import (
    IntervalDue,
    IntervalStatus,
    OdometerEstimate,
    add_months,
    estimate_odometer,
    interval_due,
)

T = date(2026, 12, 16)


def test_estimate_extrapolates_from_recent_rate() -> None:
    est = estimate_odometer([(date(2026, 1, 1), 10_000), (date(2026, 7, 1), 15_000)], T)
    assert est is not None
    assert est.km == 19_641
    assert est.km_per_day == pytest.approx(27.6243, abs=1e-3)
    assert est.last_reading_on == date(2026, 7, 1)


def test_estimate_without_enough_span_uses_last_reading() -> None:
    est = estimate_odometer([(date(2026, 12, 1), 10_000), (date(2026, 12, 10), 10_300)], T)
    assert est is not None
    assert est.km == 10_300
    assert est.km_per_day is None


def test_estimate_falls_back_to_two_latest_when_window_is_sparse() -> None:
    # Only the second reading is inside the last 365 days.
    est = estimate_odometer([(date(2024, 12, 16), 0), (date(2025, 12, 16), 3_650)], T)
    assert est is not None
    assert est.km_per_day == pytest.approx(10.0)
    assert est.km == 7_300


def test_estimate_uses_only_the_window_when_it_has_two_readings() -> None:
    readings = [(date(2020, 1, 1), 0), (date(2026, 1, 1), 100_000), (date(2026, 7, 1), 101_810)]
    est = estimate_odometer(readings, T)
    assert est is not None
    assert est.km_per_day == pytest.approx(10.0)


def test_estimate_single_reading() -> None:
    assert estimate_odometer([(date(2026, 7, 1), 5_000)], T) == OdometerEstimate(
        km=5_000, as_of=T, km_per_day=None, last_reading_on=date(2026, 7, 1)
    )


def test_estimate_none_without_readings() -> None:
    assert estimate_odometer([], T) is None


def test_add_months_clamps() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2027, 11, 30), 3) == date(2028, 2, 29)
    assert add_months(date(2026, 6, 20), 6) == date(2026, 12, 20)


def test_no_history() -> None:
    due = interval_due(
        every_km=8000, every_months=6, last_done_on=None, last_done_km=None, estimate=None, today=T
    )
    assert due.status is IntervalStatus.NO_HISTORY


def test_months_only_without_readings_is_due_soon() -> None:
    due = interval_due(
        every_km=None,
        every_months=6,
        last_done_on=date(2026, 6, 20),
        last_done_km=None,
        estimate=None,
        today=T,
    )
    assert due == IntervalDue(IntervalStatus.DUE_SOON, date(2026, 12, 20), None)


def test_months_limit_passed_is_overdue() -> None:
    due = interval_due(
        every_km=None,
        every_months=6,
        last_done_on=date(2026, 6, 1),
        last_done_km=None,
        estimate=None,
        today=T,
    )
    assert due.status is IntervalStatus.OVERDUE


def _estimate(km: int) -> OdometerEstimate:
    return OdometerEstimate(km=km, as_of=T, km_per_day=30.0, last_reading_on=date(2026, 12, 1))


def test_km_limit_overdue_first() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=12,
        last_done_on=date(2026, 10, 1),
        last_done_km=10_000,
        estimate=_estimate(18_200),
        today=T,
    )
    assert due == IntervalDue(IntervalStatus.OVERDUE, date(2027, 10, 1), 18_000)


def test_km_within_1000_is_due_soon() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=12,
        last_done_on=date(2026, 10, 1),
        last_done_km=10_000,
        estimate=_estimate(17_000),
        today=T,
    )
    assert due.status is IntervalStatus.DUE_SOON


def test_ok_when_far_from_both_limits() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=12,
        last_done_on=date(2026, 10, 1),
        last_done_km=10_000,
        estimate=_estimate(12_000),
        today=T,
    )
    assert due.status is IntervalStatus.OK


def test_km_skipped_without_estimate() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=None,
        last_done_on=date(2026, 10, 1),
        last_done_km=10_000,
        estimate=None,
        today=T,
    )
    assert due == IntervalDue(IntervalStatus.OK, None, 18_000)


def test_km_limit_unknown_when_last_service_has_no_km() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=None,
        last_done_on=date(2026, 10, 1),
        last_done_km=None,
        estimate=_estimate(50_000),
        today=T,
    )
    assert due == IntervalDue(IntervalStatus.NEEDS_KM, None, None)


def test_km_unknown_does_not_hide_a_month_limit() -> None:
    due = interval_due(
        every_km=8_000,
        every_months=6,
        last_done_on=date(2026, 10, 1),
        last_done_km=None,
        estimate=_estimate(50_000),
        today=T,
    )
    assert due == IntervalDue(IntervalStatus.OK, date(2027, 4, 1), None)


def test_due_today_is_due_soon_not_overdue() -> None:
    due = interval_due(
        every_km=None,
        every_months=6,
        last_done_on=date(2026, 6, 16),
        last_done_km=None,
        estimate=None,
        today=T,
    )
    assert due.status is IntervalStatus.DUE_SOON


def test_the_day_after_the_due_date_is_overdue() -> None:
    due = interval_due(
        every_km=None,
        every_months=6,
        last_done_on=date(2026, 6, 15),
        last_done_km=None,
        estimate=None,
        today=T,
    )
    assert due.status is IntervalStatus.OVERDUE
