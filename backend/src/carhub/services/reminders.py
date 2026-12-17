"""Reminding owners when a service is coming due.

A daily check records one :class:`ServiceReminder` per interval and due cycle (from
one logged service to the next) once the service is due soon or overdue, and queues
one email job for each new reminder in the same transaction. The unique key on
``(interval_id, last_log_id)`` makes the check safe to run any number of times.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from carhub.models import ServiceInterval, ServiceReminder, Vehicle
from carhub.services import maintenance
from carhub.services.maintenance import IntervalStatus
from carhub.services.notifications import NOTIFY_MAX_ATTEMPTS
from carhub.worker.queue import NewJob, enqueue_many

CHECK_SERVICE_REMINDERS = "check_service_reminders"
NOTIFY_SERVICE_REMINDER = "notify_service_reminder"
_DUE = (IntervalStatus.DUE_SOON, IntervalStatus.OVERDUE)


def queue_due_reminders(session: Session, today: date) -> list[int]:
    """Record a reminder for every interval that has come due in its current cycle
    and doesn't have one yet, and queue its email, in the caller's transaction.

    Returns the ids of the new reminders.
    """
    vehicles = session.scalars(
        select(Vehicle)
        .where(Vehicle.id.in_(select(ServiceInterval.vehicle_id)))
        .order_by(Vehicle.id)
    ).all()
    new_ids: list[int] = []
    for vehicle in vehicles:
        for state in maintenance.maintenance_status(session, vehicle, today).intervals:
            if state.due.status not in _DUE or state.last is None:
                continue
            reminder_id = session.scalar(
                insert(ServiceReminder)
                .values(
                    interval_id=state.interval.id,
                    last_log_id=state.last.id,
                    due_on=state.due.due_on,
                    due_km=state.due.due_km,
                )
                .on_conflict_do_nothing(index_elements=["interval_id", "last_log_id"])
                .returning(ServiceReminder.id)
            )
            if reminder_id is not None:
                new_ids.append(reminder_id)
    enqueue_many(
        session,
        (
            NewJob(
                NOTIFY_SERVICE_REMINDER,
                {"reminder_id": reminder_id},
                dedupe_key=f"{NOTIFY_SERVICE_REMINDER}:{reminder_id}",
                max_attempts=NOTIFY_MAX_ATTEMPTS,
            )
            for reminder_id in new_ids
        ),
    )
    return new_ids
