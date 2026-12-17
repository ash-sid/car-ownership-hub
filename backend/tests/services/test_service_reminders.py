"""Service reminders: one per due cycle, however often the daily check runs."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from carhub.models import Job, MaintenanceLog, ServiceInterval, ServiceReminder, Vehicle
from carhub.services import reminders
from tests.factories import make_vehicle

T = date(2026, 12, 16)


def _log(session: Session, vehicle: Vehicle, on: date, service_type: str = "oil_change") -> int:
    log = MaintenanceLog(
        vehicle_id=vehicle.id, service_type=service_type, label_key="", serviced_on=on
    )
    session.add(log)
    session.flush()
    return log.id


def _interval(
    session: Session, vehicle: Vehicle, months: int, service_type: str = "oil_change"
) -> int:
    interval = ServiceInterval(
        vehicle_id=vehicle.id, service_type=service_type, label_key="", every_months=months
    )
    session.add(interval)
    session.flush()
    return interval.id


def _queue(session: Session, today: date = T) -> list[int]:
    ids = reminders.queue_due_reminders(session, today)
    session.commit()
    return ids


def _jobs(session: Session) -> list[Job]:
    return list(session.scalars(select(Job).order_by(Job.id)))


def test_due_interval_gets_one_reminder_and_job(session: Session) -> None:
    car = make_vehicle(session)
    log_id = _log(session, car, date(2026, 6, 1))
    interval_id = _interval(session, car, 6)  # due 2026-12-01: overdue

    ids = _queue(session)

    [reminder] = session.scalars(select(ServiceReminder)).all()
    assert ids == [reminder.id]
    assert (reminder.interval_id, reminder.last_log_id) == (interval_id, log_id)
    assert (reminder.due_on, reminder.due_km, reminder.notified_at) == (
        date(2026, 12, 1),
        None,
        None,
    )
    [job] = _jobs(session)
    assert job.type == reminders.NOTIFY_SERVICE_REMINDER
    assert job.payload == {"reminder_id": reminder.id}


def test_rerun_same_day_adds_nothing(session: Session) -> None:
    car = make_vehicle(session)
    _log(session, car, date(2026, 6, 1))
    _interval(session, car, 6)
    _queue(session)

    assert _queue(session) == []
    assert _queue(session, date(2026, 12, 20)) == []
    assert session.scalar(select(func.count()).select_from(ServiceReminder)) == 1
    assert len(_jobs(session)) == 1


def test_new_service_starts_new_cycle(session: Session) -> None:
    car = make_vehicle(session)
    _log(session, car, date(2026, 6, 1))
    _interval(session, car, 6)
    _queue(session)
    newer = _log(session, car, date(2026, 12, 10))
    session.commit()

    assert _queue(session) == []  # just done: next due 2027-06-10
    [second] = _queue(session, date(2027, 6, 1))
    assert session.get_one(ServiceReminder, second).last_log_id == newer


def test_ok_and_no_history_intervals_get_none(session: Session) -> None:
    car = make_vehicle(session)
    _log(session, car, date(2026, 11, 1))
    _interval(session, car, 6)  # due 2027-05-01: ok
    _interval(session, car, 12, service_type="battery")  # never logged
    assert _queue(session) == []


def test_covers_every_owner(session: Session) -> None:
    for email in ("a@example.com", "b@example.com"):
        car = make_vehicle(session, email=email)
        _log(session, car, date(2026, 6, 1))
        _interval(session, car, 6)
    assert len(_queue(session)) == 2
