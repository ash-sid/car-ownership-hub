"""Checks that keep bad upstream data and failing jobs from going unnoticed."""

import logging
from collections.abc import Mapping
from datetime import datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import Connection, Engine, select, text
from sqlalchemy.orm import Session

from carhub.models import DataQualityAlert, IngestionRun, Job
from carhub.pipeline.errors import IngestError
from carhub.services.email import EmailSender
from carhub.services.notifications import NOTIFY_RECALL
from carhub.services.reminders import NOTIFY_SERVICE_REMINDER
from carhub.services.spikes import NOTIFY_COMPLAINT_SPIKE

log = logging.getLogger(__name__)

CHECK_DATA_QUALITY = "check_data_quality"

# A full dump that shrinks past this share of the last good run is treated as truncated.
# Recalls only ever grow slowly; the complaints file also loses rows to corrections.
RECALLS_MIN_RATIO = 0.9
COMPLAINTS_MIN_RATIO = 0.8
COMMUNICATIONS_MIN_RATIO = 0.9

# Email jobs that ran out of retries are tried again by the daily check, for this long
# after they failed: long enough to outlast a mail outage over a weekend, short enough
# that a job that can never succeed doesn't retry for ever.
NOTIFY_JOB_TYPES = (NOTIFY_RECALL, NOTIFY_SERVICE_REMINDER, NOTIFY_COMPLAINT_SPIKE)
NOTIFY_RETRY_WINDOW = timedelta(days=3)

_REQUEUE_FAILED_NOTIFICATIONS = text(
    """
    UPDATE jobs j
    SET status = 'queued', attempts = 0, run_after = now(), finished_at = NULL,
        locked_by = NULL, locked_until = NULL
    WHERE j.status = 'failed' AND j.type = ANY(:types)
      AND j.finished_at > now() - make_interval(secs => :window)
      AND NOT EXISTS (
          SELECT 1 FROM jobs other
          WHERE other.dedupe_key = j.dedupe_key AND other.status IN ('queued', 'running')
      )
    """
)

# The baseline is the largest of the last few succeeded runs, not just the latest: a
# small hand-picked ``--file`` load in between would otherwise become the yardstick, and
# a truncated download could pass against it.
BASELINE_RUNS = 5

_PREVIOUS_ROWS = text(
    """
    SELECT max(recent.staged) FROM (
        SELECT p.rows_read - p.rows_skipped AS staged
        FROM ingestion_runs p
        JOIN ingestion_runs cur ON cur.source = p.source AND cur.id = :run_id
        WHERE p.status = 'succeeded' AND p.id <> cur.id
        ORDER BY p.id DESC
        LIMIT :runs
    ) recent
    """
)


def check_row_count(conn: Connection, run_id: int, staged_rows: int, min_ratio: float) -> None:
    """Refuse a full load that is far smaller than the recent succeeded runs of the same source.

    Compares the rows staged now with the most any of the last few runs staged (read minus
    skipped). Raises :class:`IngestError`, which rolls the load back, so a truncated or
    broken download never replaces good data. The first run of a source has nothing to
    compare with and passes.
    """
    previous = conn.execute(_PREVIOUS_ROWS, {"run_id": run_id, "runs": BASELINE_RUNS}).scalar()
    if previous is not None and staged_rows < min_ratio * previous:
        raise IngestError(
            f"Source has {staged_rows} rows, but the previous run had {previous} "
            f"(minimum {min_ratio:.0%}); refusing to load."
        )


def requeue_failed_notifications(engine: Engine) -> int:
    """Give email jobs that ran out of retries another round of attempts.

    The alert's row stays un-notified when its job fails, and its unique key stops the
    scheduled checks queueing it again, so without this the owner is never told. Call it
    after :func:`run_check`, so the operator has been told about the failure first.
    Returns how many jobs were requeued.
    """
    with engine.begin() as conn:
        result = conn.execute(
            _REQUEUE_FAILED_NOTIFICATIONS,
            {"types": list(NOTIFY_JOB_TYPES), "window": NOTIFY_RETRY_WINDOW.total_seconds()},
        )
    return result.rowcount


def _problems(
    session: Session, now: datetime, stale_after: Mapping[str, timedelta]
) -> dict[tuple[str, str], str]:
    """Every problem that holds right now, as ``(kind, subject) -> detail``."""
    found: dict[tuple[str, str], str] = {}
    for source, limit in stale_after.items():
        runs = list(session.scalars(select(IngestionRun).where(IngestionRun.source == source)))
        last_ok = max(
            (r.finished_at for r in runs if r.status == "succeeded" and r.finished_at),
            default=None,
        )
        # A source that has never run isn't compared with anything yet; one that has
        # only ever failed is stale.
        if last_ok is None and any(r.status == "failed" for r in runs):
            found[("stale_ingest", source)] = f"{source} has never succeeded."
        elif last_ok is not None and now - last_ok > limit:
            found[("stale_ingest", source)] = (
                f"{source} last succeeded {last_ok:%Y-%m-%d %H:%M} UTC, "
                f"more than {limit.days} days ago."
            )
    for job in session.scalars(select(Job).where(Job.status == "failed").order_by(Job.id)):
        found[("failed_job", f"job:{job.id}")] = f"{job.type} job {job.id} failed: {job.last_error}"
    return found


def _build_email(alert_email: str, new: Mapping[tuple[str, str], str]) -> EmailMessage:
    message = EmailMessage()
    message["To"] = alert_email
    message["Subject"] = f"Car Ownership Hub: {len(new)} data problem{'s' if len(new) != 1 else ''}"
    lines = ["The daily data check found:", ""]
    lines += [f"- {detail}" for detail in new.values()]
    lines += ["", "Each problem is reported once, and again if it clears and comes back."]
    message.set_content("\n".join(lines))
    return message


def run_check(
    engine: Engine,
    now: datetime,
    sender: EmailSender | None,
    alert_email: str | None,
    stale_after: Mapping[str, timedelta],
) -> list[tuple[str, str]]:
    """Find stale ingests and failed jobs, and tell the operator about new ones.

    ``stale_after`` maps an ingestion run source to how long it may go without a
    succeeded run. A problem is recorded in ``data_quality_alerts`` when first seen and
    reported once, by one email for all the new ones (or the log, without
    ``alert_email`` or a sender). Its row is deleted when the problem no longer holds. Returns the
    ``(kind, subject)`` of the new problems.
    """
    with Session(engine) as session, session.begin():
        current = _problems(session, now, stale_after)
        known = {(a.kind, a.subject): a for a in session.scalars(select(DataQualityAlert))}
        for key, alert in known.items():
            if key not in current:
                session.delete(alert)
        new = {key: detail for key, detail in current.items() if key not in known}
        rows = [DataQualityAlert(kind=k, subject=s, detail=d) for (k, s), d in new.items()]
        session.add_all(rows)
        if new and alert_email and sender is not None:
            sender.send(_build_email(alert_email, new))
            for row in rows:
                row.notified_at = now
        for detail in new.values():
            log.warning("Data quality: %s", detail)
    return list(new)
