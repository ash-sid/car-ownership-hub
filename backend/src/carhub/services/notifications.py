"""Emailing owners when a recall starts to apply to one of their vehicles.

Each new vehicle-recall match gets one ``notify_recall`` job, queued in the same
transaction that created the match. The job sends at most one email per match:

* the match row is locked (``SELECT ... FOR UPDATE``) for the whole send, so two
  workers running the same job queue up behind each other;
* the email is skipped if ``notified_at`` is already set, and ``notified_at`` is set
  in the same transaction as the send.

The one gap left is a crash after the SMTP server accepted the message but before
the transaction committed. The job would then run again and send a second copy.
No mail system can close that gap fully. A local transaction can't also commit the
remote SMTP server's acceptance.
"""

import logging
from collections.abc import Iterable
from email.message import EmailMessage
from enum import StrEnum

from sqlalchemy import Connection, Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Recall, User, Vehicle, VehicleRecallMatch
from carhub.services import recall_notice
from carhub.services.email import EmailSender
from carhub.worker.queue import NewJob, enqueue_many

log = logging.getLogger(__name__)

NOTIFY_RECALL = "notify_recall"
# With the queue's backoff (30 s doubling, capped at 1 h), 10 attempts ride out a
# mail server outage of several hours.
NOTIFY_MAX_ATTEMPTS = 10
_MAX_SUBJECT_COMPONENT = 60


class AlertOutcome(StrEnum):
    SENT = "sent"
    ALREADY_SENT = "already_sent"
    NOT_NEEDED = "not_needed"  # the owner already marked it fixed or not applicable
    GONE = "gone"  # the vehicle (and so the match) was deleted


def enqueue_recall_alerts(conn: Connection | Session, match_ids: Iterable[int]) -> list[int]:
    """Queue one alert job per new match, in the caller's transaction."""
    return enqueue_many(
        conn,
        (
            NewJob(
                NOTIFY_RECALL,
                {"match_id": match_id},
                dedupe_key=f"{NOTIFY_RECALL}:{match_id}",
                max_attempts=NOTIFY_MAX_ATTEMPTS,
            )
            for match_id in match_ids
        ),
    )


def send_recall_alert(engine: Engine, match_id: int, sender: EmailSender) -> AlertOutcome:
    """Email the owner about one match, unless that already happened or isn't needed."""
    with Session(engine) as session, session.begin():
        row = session.execute(
            select(VehicleRecallMatch, Vehicle, Recall, User)
            .join(Vehicle, Vehicle.id == VehicleRecallMatch.vehicle_id)
            .join(Recall, Recall.id == VehicleRecallMatch.recall_id)
            .join(User, User.id == Vehicle.user_id)
            .where(VehicleRecallMatch.id == match_id)
            .with_for_update(of=VehicleRecallMatch)
        ).one_or_none()
        if row is None:
            return AlertOutcome.GONE
        match, vehicle, recall, user = row
        if match.notified_at is not None:
            return AlertOutcome.ALREADY_SENT
        if match.status != "needs_attention":
            return AlertOutcome.NOT_NEEDED
        sender.send(build_recall_email(user, vehicle, recall))
        match.notified_at = func.now()
        log.info(
            "Sent recall alert for match %d (%s %s)",
            match_id,
            recall.source,
            recall.campaign_number,
        )
    return AlertOutcome.SENT


def vehicle_name(vehicle: Vehicle) -> str:
    name = f"{vehicle.model_year} {vehicle.make} {vehicle.model}"
    return f"{name} ({vehicle.nickname})" if vehicle.nickname else name


def build_recall_email(user: User, vehicle: Vehicle, recall: Recall) -> EmailMessage:
    """A plain-text alert about one recall on one vehicle."""
    component = (recall.component or "").split(";")[0].strip()
    if len(component) > _MAX_SUBJECT_COMPONENT:
        component = component[: _MAX_SUBJECT_COMPONENT - 1].rstrip() + "…"
    subject = f"Recall for your {vehicle_name(vehicle)}"
    if component:
        subject += f": {component}"

    publisher = "NHTSA" if recall.source == "NHTSA" else "Transport Canada"
    issued = f" (issued {recall.recall_date.isoformat()})" if recall.recall_date else ""
    lines = [
        f"A safety recall applies to your {vehicle_name(vehicle)}.",
        "",
        f"Recall: {publisher} {recall.campaign_number}{issued}",
    ]
    if recall.component:
        lines.append(f"Component: {recall.component}")
    for heading, text in (
        ("Summary", recall.summary),
        ("Consequence", recall.consequence),
        ("Remedy", recall.remedy),
    ):
        if text:
            lines += ["", f"{heading}:", text]
    official_url = recall_notice.official_recall_url(recall.source, recall.campaign_number)
    lines += [
        "",
        f"Official recall page: {official_url}",
        "",
        recall_notice.DISCLAIMER,
        "",
    ]
    for check in recall_notice.VIN_CHECKS:
        lines.append(f"- {check.label}: {check.how}")
        if check.url:  # on its own line, so mail clients link it cleanly
            lines.append(f"  {check.url}")
    lines += [
        "",
        "Once the repair is done, or if the recall doesn't cover your car, mark it in "
        "your garage so it stops counting as needing attention.",
        "",
        "Car Ownership Hub",
    ]

    message = EmailMessage()
    message["To"] = user.email
    message["Subject"] = subject
    message.set_content("\n".join(lines))
    return message
