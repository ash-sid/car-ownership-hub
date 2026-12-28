"""Emailing owners when recalls start to apply to one of their vehicles.

Each new vehicle-recall match gets one ``notify_recall`` job, queued in the same
transaction that created the match. When a job runs, it emails about *every* match of
that vehicle still waiting for an alert, so an ingest that adds several recalls to one
car sends one email, and the other jobs find nothing left to do. A recall that both
NHTSA and Transport Canada publish is shown once (see :mod:`recall_pairing`), and a
record whose twin the owner was already told about, or already handled, isn't sent
again.

At most one email covers each match:

* the vehicle row is locked (``SELECT ... FOR UPDATE``) for the whole send, so jobs for
  the same vehicle queue up behind each other;
* only matches with ``notified_at`` unset are included, and ``notified_at`` is set in
  the same transaction as the send.

The one gap left is a crash after the SMTP server accepted the message but before
the transaction committed. The job would then run again and send a second copy.
A local transaction can't also commit the remote SMTP server's acceptance, so this
gap can't be closed completely.
"""

import logging
from collections.abc import Iterable, Sequence
from email.message import EmailMessage
from enum import StrEnum

from sqlalchemy import Connection, Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Recall, User, Vehicle, VehicleRecallMatch
from carhub.services import recall_notice
from carhub.services.auth import wants_email
from carhub.services.email import EmailSender
from carhub.services.recall_pairing import group_same, same_recall
from carhub.worker.queue import NewJob, enqueue_many

log = logging.getLogger(__name__)

NOTIFY_RECALL = "notify_recall"
# With the queue's backoff (30 s doubling, capped at 1 h), 10 attempts ride out a
# mail server outage of several hours.
NOTIFY_MAX_ATTEMPTS = 10
_MAX_SUBJECT_COMPONENT = 60


class AlertReason(StrEnum):
    NEW_RECALL = "new_recall"  # a recall started to apply to a saved vehicle
    VEHICLE_ADDED = "vehicle_added"  # summary of the recalls listed for a new vehicle


class AlertOutcome(StrEnum):
    SENT = "sent"
    ALREADY_SENT = "already_sent"
    COVERED = "covered"  # another job's email already included it, or its twin
    NOT_NEEDED = "not_needed"  # the owner already marked it fixed or not applicable
    GONE = "gone"  # the vehicle (and so the match) was deleted
    MUTED = "muted"  # the owner switched this kind of email off


def enqueue_recall_alerts(
    conn: Connection | Session,
    match_ids: Iterable[int],
    reason: AlertReason = AlertReason.NEW_RECALL,
) -> list[int]:
    """Queue one alert job per new match, in the caller's transaction."""
    payload_extra = {} if reason is AlertReason.NEW_RECALL else {"reason": reason.value}
    return enqueue_many(
        conn,
        (
            NewJob(
                NOTIFY_RECALL,
                {"match_id": match_id, **payload_extra},
                dedupe_key=f"{NOTIFY_RECALL}:{match_id}",
                max_attempts=NOTIFY_MAX_ATTEMPTS,
            )
            for match_id in match_ids
        ),
    )


def waiting_match_ids(conn: Connection | Session) -> list[int]:
    """Matches that should have been emailed but weren't, with no alert job queued.

    This catches a recall that came back after being retired: its alert job ran while
    it was retired, skipped it, and nothing queues another. Matches the owner has
    switched recall emails off for are left waiting on purpose, as are ones they've
    already dealt with.
    """
    return list(
        conn.execute(
            select(VehicleRecallMatch.id)
            .join(Recall, Recall.id == VehicleRecallMatch.recall_id)
            .join(Vehicle, Vehicle.id == VehicleRecallMatch.vehicle_id)
            .join(User, User.id == Vehicle.user_id)
            .where(
                VehicleRecallMatch.notified_at.is_(None),
                VehicleRecallMatch.status == "needs_attention",
                Recall.retired_at.is_(None),
                User.emails_enabled.is_(True),
                User.email_recalls.is_(True),
            )
            .order_by(VehicleRecallMatch.id)
        ).scalars()
    )


def queue_new_recall_alerts(conn: Connection | Session, new_match_ids: Iterable[int]) -> list[int]:
    """Queue alerts for the matches just created and any that are still waiting."""
    ids = dict.fromkeys([*new_match_ids, *waiting_match_ids(conn)])
    return enqueue_recall_alerts(conn, ids)


def send_recall_alert(
    engine: Engine,
    match_id: int,
    sender: EmailSender,
    reason: AlertReason = AlertReason.NEW_RECALL,
) -> AlertOutcome:
    """Email the owner about this match and any others of the vehicle still waiting,
    unless that already happened or isn't needed."""
    with Session(engine) as session, session.begin():
        vehicle = session.scalars(
            select(Vehicle)
            .join(VehicleRecallMatch, VehicleRecallMatch.vehicle_id == Vehicle.id)
            .where(VehicleRecallMatch.id == match_id)
            .with_for_update(of=Vehicle)
        ).one_or_none()
        if vehicle is None:
            return AlertOutcome.GONE
        rows = session.execute(
            select(VehicleRecallMatch, Recall)
            .join(Recall, Recall.id == VehicleRecallMatch.recall_id)
            .where(VehicleRecallMatch.vehicle_id == vehicle.id)
            .order_by(Recall.recall_date.desc().nulls_last(), Recall.id)
        ).all()
        trigger, trigger_recall = next((m, r) for m, r in rows if m.id == match_id)
        if trigger.notified_at is not None:
            return AlertOutcome.ALREADY_SENT
        user = session.get_one(User, vehicle.user_id)
        if not wants_email(user, "recalls"):
            # Left un-notified on purpose: the next recall email after the owner
            # switches this back on lists what is still waiting.
            return AlertOutcome.MUTED

        waiting = [(m, r) for m, r in rows if m.notified_at is None]
        # A recall the source has withdrawn (retired) is neither news nor a reason to wait.
        pending = [
            (m, r) for m, r in waiting if m.status == "needs_attention" and r.retired_at is None
        ]
        # Told about, or handled by the owner: a twin of one of these isn't news.
        settled = [r for m, r in rows if m.notified_at is not None or m.status != "needs_attention"]
        news = [r for _, r in pending if not any(same_recall(r, s) for s in settled)]

        if news:
            sender.send(build_recall_email(user, vehicle, group_same(news), reason))
            log.info("Sent a recall alert for vehicle %d (%d recalls)", vehicle.id, len(news))
        for match, _ in pending:
            match.notified_at = func.now()
        if trigger.status != "needs_attention" or trigger_recall.retired_at is not None:
            return AlertOutcome.NOT_NEEDED
        sent_trigger = any(r.id == trigger.recall_id for r in news)
    return AlertOutcome.SENT if sent_trigger else AlertOutcome.COVERED


def vehicle_name(vehicle: Vehicle) -> str:
    name = f"{vehicle.model_year} {vehicle.make} {vehicle.model}"
    return f"{name} ({vehicle.nickname})" if vehicle.nickname else name


def _issued(recall: Recall) -> str:
    return f" (issued {recall.recall_date.isoformat()})" if recall.recall_date else ""


def _publisher(recall: Recall) -> str:
    return "NHTSA" if recall.source == "NHTSA" else "Transport Canada"


def _short_component(recall: Recall) -> str:
    component = (recall.component or "").split(";")[0].strip()
    if len(component) > _MAX_SUBJECT_COMPONENT:
        component = component[: _MAX_SUBJECT_COMPONENT - 1].rstrip() + "…"
    return component


def _describe(group: Sequence[Recall]) -> list[str]:
    main, *others = group
    lines = [f"Recall: {_publisher(main)} {main.campaign_number}{_issued(main)}"]
    if main.component:
        lines.append(f"Component: {main.component}")
    for heading, text in (
        ("Summary", main.summary),
        ("Consequence", main.consequence),
        ("Remedy", main.remedy),
    ):
        if text:
            lines += ["", f"{heading}:", text]
    lines += ["", f"Official recall page: {official_recall_url(main)}"]
    for other in others:
        lines += [
            f"Also published by {_publisher(other)} as {other.campaign_number}{_issued(other)}:",
            f"  {official_recall_url(other)}",
        ]
    return lines


def official_recall_url(recall: Recall) -> str:
    return recall_notice.official_recall_url(recall.source, recall.campaign_number)


def build_recall_email(
    user: User,
    vehicle: Vehicle,
    groups: Sequence[Sequence[Recall]],
    reason: AlertReason = AlertReason.NEW_RECALL,
) -> EmailMessage:
    """A plain-text alert listing recalls on one vehicle. Each group is one recall,
    possibly published by both sources."""
    if not groups:
        raise ValueError("No recalls to send.")
    name = vehicle_name(vehicle)
    count = "1 recall" if len(groups) == 1 else f"{len(groups)} recalls"
    if reason is AlertReason.VEHICLE_ADDED:
        subject = f"{count.capitalize()} listed for your {name}"
        lines = [
            f"You added your {name} to your garage. Public recall data lists {count} "
            "for it, described below. From now on you'll get an email when a new recall "
            "applies.",
            "",
        ]
    elif len(groups) == 1:
        component = _short_component(groups[0][0])
        subject = f"Recall for your {name}" + (f": {component}" if component else "")
        lines = [f"A safety recall applies to your {name}.", ""]
    else:
        subject = f"{len(groups)} recalls for your {name}"
        lines = [f"{len(groups)} safety recalls apply to your {name}.", ""]

    for number, group in enumerate(groups, start=1):
        if len(groups) > 1:
            lines += [f"--- {number} of {len(groups)} ---", ""]
        lines += [*_describe(group), ""]

    lines += [recall_notice.DISCLAIMER, ""]
    for check in recall_notice.notice_checks(vehicle.make_key):
        lines.append(f"- {check.label}: {check.how}")
        if check.url:  # on its own line, so mail clients link it cleanly
            lines.append(f"  {check.url}")
    lines += [
        "",
        "Once a repair is done, or if a recall doesn't cover your car, mark it in your "
        "garage so it stops counting as needing attention.",
        "",
        "Car Ownership Hub",
    ]

    message = EmailMessage()
    message["To"] = user.email
    message["Subject"] = subject
    message.set_content("\n".join(lines))
    return message
