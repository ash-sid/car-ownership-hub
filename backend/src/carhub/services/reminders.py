"""Reminding owners when a service is coming due.

A daily check records one :class:`ServiceReminder` per interval and due cycle (from
one logged service to the next) once the service is due soon or overdue, and queues
one email job for each new reminder in the same transaction. The unique key on
``(interval_id, last_log_id)`` makes the check safe to run any number of times.

Sending follows the recall alerts (see :mod:`notifications`): the vehicle row is
locked for the whole send, every reminder of that vehicle still waiting goes into one
email, and ``notified_at`` is set in the same transaction.
"""

import logging
from collections.abc import Sequence
from datetime import date
from email.message import EmailMessage

from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from carhub.models import ServiceInterval, ServiceReminder, User, Vehicle
from carhub.services import maintenance
from carhub.services.auth import wants_email
from carhub.services.email import EmailSender
from carhub.services.maintenance import IntervalState, IntervalStatus
from carhub.services.notifications import NOTIFY_MAX_ATTEMPTS, AlertOutcome, vehicle_name
from carhub.worker.queue import NewJob, enqueue_many

log = logging.getLogger(__name__)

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


def send_service_reminder(
    engine: Engine, reminder_id: int, sender: EmailSender, today: date | None = None
) -> AlertOutcome:
    """Email the owner about this reminder and any others of the vehicle still waiting.

    A reminder whose service has been logged since, or that is no longer due (its
    interval was changed), is marked done without being included.
    """
    today = today or date.today()
    with Session(engine) as session, session.begin():
        vehicle = session.scalars(
            select(Vehicle)
            .join(ServiceInterval, ServiceInterval.vehicle_id == Vehicle.id)
            .join(ServiceReminder, ServiceReminder.interval_id == ServiceInterval.id)
            .where(ServiceReminder.id == reminder_id)
            .with_for_update(of=Vehicle)
        ).one_or_none()
        if vehicle is None:
            return AlertOutcome.GONE
        trigger = session.get_one(ServiceReminder, reminder_id)
        if trigger.notified_at is not None:
            return AlertOutcome.ALREADY_SENT

        waiting = session.scalars(
            select(ServiceReminder)
            .join(ServiceInterval, ServiceInterval.id == ServiceReminder.interval_id)
            .where(ServiceInterval.vehicle_id == vehicle.id, ServiceReminder.notified_at.is_(None))
            .order_by(ServiceReminder.id)
        ).all()
        states = {
            s.interval.id: s
            for s in maintenance.maintenance_status(session, vehicle, today).intervals
        }
        user = session.get_one(User, vehicle.user_id)
        if not wants_email(user, "reminders"):
            # A reminder can't be queued again for the same cycle, so it is dropped.
            for reminder in waiting:
                reminder.notified_at = func.now()
            return AlertOutcome.MUTED
        still_due = [
            r
            for r in waiting
            if (state := states.get(r.interval_id)) is not None
            and state.last is not None
            and state.last.id == r.last_log_id
            and state.due.status in _DUE
        ]
        if still_due:
            items = [states[r.interval_id] for r in still_due]
            sender.send(build_reminder_email(user, vehicle, items))
            log.info("Sent a service reminder for vehicle %d (%d services)", vehicle.id, len(items))
        for reminder in waiting:
            reminder.notified_at = func.now()
        sent_trigger = any(r.id == reminder_id for r in still_due)
    return AlertOutcome.SENT if sent_trigger else AlertOutcome.COVERED


def _service_name(state: IntervalState) -> str:
    return state.interval.label or maintenance.service_type_label(state.interval.service_type)


def _describe(state: IntervalState) -> list[str]:
    due, last = state.due, state.last
    when = "overdue" if due.status is IntervalStatus.OVERDUE else "due soon"
    limits = []
    if due.due_on is not None:
        limits.append(f"on {due.due_on.isoformat()}")
    if due.due_km is not None:
        limits.append(f"at {due.due_km:,} km")
    lines = [f"{_service_name(state)}: {when}"]
    if limits:
        suffix = ", whichever comes first" if len(limits) == 2 else ""
        lines.append(f"  Due {' or '.join(limits)}{suffix}.")
    if last is not None:
        at_km = f" at {last.km:,} km" if last.km is not None else ""
        lines.append(f"  Last done {last.serviced_on.isoformat()}{at_km}.")
    return lines


def build_reminder_email(
    user: User, vehicle: Vehicle, items: Sequence[IntervalState]
) -> EmailMessage:
    """A plain-text reminder listing the services due on one vehicle."""
    if not items:
        raise ValueError("No services to remind about.")
    name = vehicle_name(vehicle)
    if len(items) == 1:
        subject = f"Service due for your {name}: {_service_name(items[0])}"
        intro = f"A service on your {name} is coming due."
    else:
        subject = f"{len(items)} services due for your {name}"
        intro = f"{len(items)} services on your {name} are coming due."
    lines = [intro, ""]
    for state in items:
        lines += [*_describe(state), ""]
    lines += [
        "Km limits are checked against an estimate from your odometer readings, so add a "
        "reading now and then to keep it accurate.",
        "",
        "When a service is done, log it in your garage. Its next reminder is then "
        "counted from that date.",
        "",
        "Car Ownership Hub",
    ]
    message = EmailMessage()
    message["To"] = user.email
    message["Subject"] = subject
    message.set_content("\n".join(lines))
    return message
