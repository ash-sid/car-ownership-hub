"""Reminder emails: sent once per reminder, batched per vehicle, skipped once the
service has been done."""

from datetime import date, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from carhub.models import MaintenanceLog, ServiceInterval, ServiceReminder, Vehicle
from carhub.services import reminders
from carhub.services.notifications import AlertOutcome
from carhub.worker.handlers import default_handlers
from carhub.worker.schedule import ALERT_SCHEDULE
from tests.factories import make_vehicle
from tests.fakes import FakeSender, drain, requeue_all

TODAY = date.today()


def _due(session: Session, vehicle: Vehicle, service_type: str, months_ago: int = 7) -> None:
    """An interval of 6 months whose service was last done ``months_ago`` months ago."""
    session.add(
        MaintenanceLog(
            vehicle_id=vehicle.id,
            service_type=service_type,
            label_key="",
            serviced_on=TODAY - timedelta(days=31 * months_ago),
            km=10_000,
        )
    )
    session.add(
        ServiceInterval(
            vehicle_id=vehicle.id, service_type=service_type, label_key="", every_months=6
        )
    )
    session.commit()


def _queue(session: Session) -> list[int]:
    ids = reminders.queue_due_reminders(session, TODAY)
    session.commit()
    return ids


def test_reminder_sent_once_across_reruns(engine: Engine, session: Session) -> None:
    car = make_vehicle(session)
    _due(session, car, "oil_change")
    sender = FakeSender()

    _queue(session)
    drain(engine, sender)
    _queue(session)
    requeue_all(engine)
    drain(engine, sender)

    assert len(sender.sent) == 1
    [message] = sender.sent
    assert message["To"] == "owner@example.com"
    assert message["Subject"] == "Service due for your 2017 HONDA CR-V: Oil change"
    body = message.get_content()
    assert "Oil change: overdue" in body
    assert "log it in your garage" in body.lower()
    session.expire_all()
    assert session.scalars(select(ServiceReminder.notified_at)).one() is not None


def test_two_due_services_one_email(engine: Engine, session: Session) -> None:
    car = make_vehicle(session)
    _due(session, car, "oil_change")
    _due(session, car, "cabin_air_filter")
    sender = FakeSender()

    first, second = _queue(session)
    assert reminders.send_service_reminder(engine, first, sender) is AlertOutcome.SENT
    assert reminders.send_service_reminder(engine, second, sender) is AlertOutcome.ALREADY_SENT

    [message] = sender.sent
    assert message["Subject"] == "2 services due for your 2017 HONDA CR-V"
    assert "Cabin air filter: overdue" in message.get_content()


def test_service_logged_before_send_is_covered(engine: Engine, session: Session) -> None:
    car = make_vehicle(session)
    _due(session, car, "oil_change")
    [reminder_id] = _queue(session)
    session.add(
        MaintenanceLog(
            vehicle_id=car.id, service_type="oil_change", label_key="", serviced_on=TODAY
        )
    )
    session.commit()
    sender = FakeSender()

    assert reminders.send_service_reminder(engine, reminder_id, sender) is AlertOutcome.COVERED
    assert sender.sent == []
    session.expire_all()
    assert session.get_one(ServiceReminder, reminder_id).notified_at is not None


def test_reminder_for_deleted_vehicle_is_gone(engine: Engine, session: Session) -> None:
    car = make_vehicle(session)
    _due(session, car, "oil_change")
    [reminder_id] = _queue(session)
    session.delete(car)
    session.commit()

    assert reminders.send_service_reminder(engine, reminder_id, FakeSender()) is AlertOutcome.GONE


def test_failed_send_is_retried_without_duplicates(engine: Engine, session: Session) -> None:
    car = make_vehicle(session)
    _due(session, car, "oil_change")
    _queue(session)
    sender = FakeSender(fail=1)

    drain(engine, sender)  # fails; retry is scheduled later
    requeue_all(engine)
    drain(engine, sender)

    assert len(sender.sent) == 1


def test_alert_schedule_runs_without_an_email_sender() -> None:
    handlers = default_handlers(None)
    assert {item.type for item in ALERT_SCHEDULE} <= set(handlers)
    [reminder_check] = [item for item in ALERT_SCHEDULE if item.name == "service-reminders"]
    assert reminder_check.type == reminders.CHECK_SERVICE_REMINDERS
    assert reminder_check.every == timedelta(days=1)
