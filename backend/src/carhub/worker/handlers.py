"""Job handlers by job type."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from carhub.config import get_settings
from carhub.pipeline.registry import PIPELINES
from carhub.services import data_quality, notifications, reminders, spikes
from carhub.services.email import EmailSender
from carhub.worker.queue import enqueue
from carhub.worker.runner import Handler, JobContext, PermanentJobError
from carhub.worker.schedule import stale_after


class InvalidJobError(PermanentJobError):
    """The job's payload doesn't describe work this handler can do."""


def run_ingest(ctx: JobContext) -> None:
    """Run one ingest pipeline. Payload: ``{"pipeline": "<name>"}``.

    Pipelines upsert full dumps, so running one twice is harmless.
    """
    name = ctx.job.payload.get("pipeline")
    if name not in PIPELINES:
        raise InvalidJobError(f"Unknown pipeline {name!r}")
    PIPELINES[name](ctx.engine, None)
    if name == "nhtsa-complaints":
        # New complaints may complete last month's counts: check for spikes now
        # rather than waiting for the weekly run.
        with ctx.engine.begin() as conn:
            enqueue(conn, spikes.DETECT_COMPLAINT_SPIKES, dedupe_key=spikes.DETECT_COMPLAINT_SPIKES)


def detect_complaint_spikes(ctx: JobContext) -> None:
    """Store last month's complaint spikes and alert affected owners."""
    spikes.run_spike_check(ctx.engine, date.today())


def notify_complaint_spike(ctx: JobContext, sender: EmailSender) -> None:
    """Email an owner about complaint spikes. Payload: ``{"alert_id": <id>}``."""
    alert_id = ctx.job.payload.get("alert_id")
    if not isinstance(alert_id, int):
        raise InvalidJobError(f"Bad alert_id {alert_id!r}")
    spikes.send_spike_alert(ctx.engine, alert_id, sender)


def notify_recall(ctx: JobContext, sender: EmailSender) -> None:
    """Email an owner about a matched recall.

    Payload: ``{"match_id": <id>}``, plus ``"reason": "vehicle_added"`` for the summary
    sent when a vehicle is added.
    """
    match_id = ctx.job.payload.get("match_id")
    if not isinstance(match_id, int):
        raise InvalidJobError(f"Bad match_id {match_id!r}")
    try:
        reason = notifications.AlertReason(ctx.job.payload.get("reason", "new_recall"))
    except ValueError as exc:
        raise InvalidJobError(str(exc)) from exc
    notifications.send_recall_alert(ctx.engine, match_id, sender, reason)


def check_service_reminders(ctx: JobContext) -> None:
    """Record reminders for services that have come due and queue their emails."""
    with Session(ctx.engine) as session, session.begin():
        reminders.queue_due_reminders(session, date.today())


def notify_service_reminder(ctx: JobContext, sender: EmailSender) -> None:
    """Email an owner about services coming due. Payload: ``{"reminder_id": <id>}``."""
    reminder_id = ctx.job.payload.get("reminder_id")
    if not isinstance(reminder_id, int):
        raise InvalidJobError(f"Bad reminder_id {reminder_id!r}")
    reminders.send_service_reminder(ctx.engine, reminder_id, sender)


def check_data_quality(ctx: JobContext, sender: EmailSender | None) -> None:
    """Tell the operator about stale ingests and failed jobs (see ``data_quality``)."""
    settings = get_settings()
    # Ingests that aren't scheduled can't be late.
    expected = stale_after() if settings.scheduled_ingest else {}
    data_quality.run_check(ctx.engine, datetime.now(UTC), sender, settings.alert_email, expected)
    # After the operator has been told, give failed email jobs another go.
    data_quality.requeue_failed_notifications(ctx.engine)


def default_handlers(sender: EmailSender | None = None) -> dict[str, Handler]:
    """Handlers for every job type. Without a ``sender``, email jobs aren't run."""
    handlers = {
        # The complaints file is several hundred MB; allow plenty of time.
        "ingest": Handler(run_ingest, lease=timedelta(hours=2)),
        reminders.CHECK_SERVICE_REMINDERS: Handler(
            check_service_reminders, lease=timedelta(minutes=10)
        ),
        spikes.DETECT_COMPLAINT_SPIKES: Handler(
            detect_complaint_spikes, lease=timedelta(minutes=10)
        ),
        # Without a sender, problems are only logged.
        data_quality.CHECK_DATA_QUALITY: Handler(
            lambda ctx: check_data_quality(ctx, sender), lease=timedelta(minutes=10)
        ),
    }
    if sender is not None:
        handlers[notifications.NOTIFY_RECALL] = Handler(
            lambda ctx: notify_recall(ctx, sender), lease=timedelta(minutes=2)
        )
        handlers[reminders.NOTIFY_SERVICE_REMINDER] = Handler(
            lambda ctx: notify_service_reminder(ctx, sender), lease=timedelta(minutes=2)
        )
        handlers[spikes.NOTIFY_COMPLAINT_SPIKE] = Handler(
            lambda ctx: notify_complaint_spike(ctx, sender), lease=timedelta(minutes=2)
        )
    return handlers
