"""Complaint spike detection: an early warning before any recall exists.

For each make, model, model year and system (the top-level component), count the
complaints NHTSA received in the last finished calendar month and compare that with
the 12 months before it. Flag the month if the count is at least
:data:`MIN_SPIKE_COUNT` and above the mean plus :data:`SIGMAS` standard deviations of
those 12 months (a month with no complaints counts as 0). The minimum keeps tiny
numbers, where the deviation is often 0, from being flagged.

Only finished months are checked, because the complaints file is refreshed weekly
and a month in progress would look low. A complaint that names several components is
counted once per system (by its ODI number).
"""

import logging
from collections.abc import Sequence
from datetime import date
from email.message import EmailMessage

from sqlalchemy import Connection, Engine, func, select, text
from sqlalchemy.orm import Session

from carhub.cache import get_cache
from carhub.models import ComplaintSpike, User, Vehicle, VehicleSpikeAlert
from carhub.services.auth import wants_email
from carhub.services.email import EmailSender
from carhub.services.maintenance import add_months
from carhub.services.notifications import NOTIFY_MAX_ATTEMPTS, AlertOutcome, vehicle_name
from carhub.worker.queue import NewJob, enqueue_many

log = logging.getLogger(__name__)

DETECT_COMPLAINT_SPIKES = "detect_complaint_spikes"
NOTIFY_COMPLAINT_SPIKE = "notify_complaint_spike"
# NHTSA's vehicle search, whose results include owner complaints. Its pages refuse
# automated requests, so this is the long-standing public URL, not a fetched one.
NHTSA_SEARCH_URL = "https://www.nhtsa.gov/recalls"

MIN_SPIKE_COUNT = 5
SIGMAS = 3
BASELINE_MONTHS = 12
LIMITED_HISTORY_MONTHS = 6
LIMITED_HISTORY_NOTE = (
    "New model year with limited complaint history, so this may partly reflect more cars "
    "on the road."
)


def last_finished_month(today: date) -> date:
    """The first day of the calendar month before ``today``'s."""
    return add_months(today.replace(day=1), -1)


# Reads only the 13 months involved, through the index on received_date (about 0.4 s
# on the full 2.2 M-row table). limited_history looks up each flagged model year's
# first complaint through the vehicle lookup index.
_DETECT = text(
    """
    WITH params AS (
        SELECT CAST(:period AS date) AS period,
               CAST(:period AS date) - make_interval(months => :baseline) AS since
    ),
    monthly AS (
        SELECT c.make_key, c.model_key, c.model_year,
               split_part(coalesce(c.component, 'UNKNOWN OR OTHER'), ':', 1) AS system,
               CAST(date_trunc('month', c.received_date) AS date) AS month,
               count(DISTINCT coalesce(c.odi_number, c.cmplid)) AS n
        FROM complaints c, params p
        WHERE c.retired_at IS NULL AND c.received_date >= p.since
          AND c.received_date < p.period + make_interval(months => 1)
        GROUP BY 1, 2, 3, 4, 5
    ),
    stats AS (
        SELECT m.make_key, m.model_key, m.model_year, m.system,
               coalesce(sum(m.n) FILTER (WHERE m.month = p.period), 0) AS count,
               coalesce(sum(m.n) FILTER (WHERE m.month < p.period), 0)
                   / CAST(:baseline AS numeric) AS mean,
               coalesce(sum(m.n * m.n) FILTER (WHERE m.month < p.period), 0)
                   / CAST(:baseline AS numeric) AS mean_sq
        FROM monthly m, params p
        GROUP BY 1, 2, 3, 4
    ),
    flagged AS (
        SELECT s.*, sqrt(greatest(s.mean_sq - s.mean * s.mean, 0)) AS std
        FROM stats s
        WHERE s.count >= :min_count
    )
    INSERT INTO complaint_spikes (
        make_key, model_key, model_year, system, period, count,
        baseline_mean, baseline_std, limited_history
    )
    SELECT f.make_key, f.model_key, f.model_year, f.system, p.period, f.count,
           f.mean, f.std,
           (SELECT min(c.received_date) FROM complaints c
            WHERE c.retired_at IS NULL
              AND c.make_key = f.make_key AND c.model_key = f.model_key
              AND c.model_year = f.model_year)
               > p.period - make_interval(months => :limited_months)
    FROM flagged f, params p
    WHERE f.count > f.mean + :sigmas * f.std
    ON CONFLICT (make_key, model_key, model_year, system, period) DO UPDATE
        SET count = EXCLUDED.count,
            baseline_mean = EXCLUDED.baseline_mean,
            baseline_std = EXCLUDED.baseline_std,
            limited_history = EXCLUDED.limited_history
        WHERE (complaint_spikes.count, complaint_spikes.baseline_mean,
               complaint_spikes.baseline_std, complaint_spikes.limited_history)
              IS DISTINCT FROM (EXCLUDED.count, EXCLUDED.baseline_mean,
                                EXCLUDED.baseline_std, EXCLUDED.limited_history)
    RETURNING id, (xmax = 0) AS inserted
    """
)


_CREATE_ALERTS = text(
    """
    INSERT INTO vehicle_spike_alerts (vehicle_id, spike_id, notified_at)
    SELECT v.id, s.id,
           CASE WHEN EXISTS (
               SELECT 1
               FROM vehicle_spike_alerts a
               JOIN complaint_spikes earlier ON earlier.id = a.spike_id
               WHERE a.vehicle_id = v.id
                 AND earlier.system = s.system
                 AND earlier.period = CAST(s.period - make_interval(months => 1) AS date)
           ) THEN now() END
    FROM complaint_spikes s
    JOIN vehicles v
      ON v.make_key = s.make_key AND v.model_key = s.model_key AND v.model_year = s.model_year
    WHERE s.id = ANY(:ids)
    ORDER BY v.id, s.id
    ON CONFLICT (vehicle_id, spike_id) DO NOTHING
    RETURNING id, notified_at IS NULL AS to_send
    """
)


def detect_spikes(conn: Connection, period: date) -> list[int]:
    """Store the spikes of the month starting ``period``, in the caller's transaction.

    A spike already stored for that month has its numbers refreshed, because the weekly
    complaints download can add more of that month's complaints after the first check.
    Rerunning with nothing new changes nothing. Returns the ids of new spikes only, so
    a refreshed one never sends a second alert.
    """
    rows = (
        conn.execute(
            _DETECT,
            {
                "period": period,
                "baseline": BASELINE_MONTHS,
                "min_count": MIN_SPIKE_COUNT,
                "sigmas": SIGMAS,
                "limited_months": LIMITED_HISTORY_MONTHS,
            },
        )
        .all()
    )
    return [row.id for row in rows if row.inserted]


def recent_spikes(
    session: Session, make_key: str, model_key: str, model_year: int, today: date
) -> list[ComplaintSpike]:
    """Spikes of the last 12 finished months for one model year, newest first."""
    since = add_months(last_finished_month(today), 1 - BASELINE_MONTHS)
    return list(
        session.scalars(
            select(ComplaintSpike)
            .where(
                ComplaintSpike.make_key == make_key,
                ComplaintSpike.model_key == model_key,
                ComplaintSpike.model_year == model_year,
                ComplaintSpike.period >= since,
            )
            .order_by(ComplaintSpike.period.desc(), ComplaintSpike.count.desc())
        )
    )


def create_spike_alerts(conn: Connection, spike_ids: Sequence[int]) -> list[int]:
    """Record an alert for every saved vehicle each new spike applies to, and queue
    its email, in the caller's transaction.

    A vehicle that had an alert about the same system the month before isn't emailed
    again: the spike is continuing, not new. Its alert is still stored, already marked
    notified, so the next month's check also sees the spike as continuing. Returns the
    ids of the alerts to email.
    """
    if not spike_ids:
        return []
    rows = conn.execute(_CREATE_ALERTS, {"ids": list(spike_ids)}).all()
    alert_ids = [alert_id for alert_id, to_send in rows if to_send]
    enqueue_many(
        conn,
        (
            NewJob(
                NOTIFY_COMPLAINT_SPIKE,
                {"alert_id": alert_id},
                dedupe_key=f"{NOTIFY_COMPLAINT_SPIKE}:{alert_id}",
                max_attempts=NOTIFY_MAX_ATTEMPTS,
            )
            for alert_id in alert_ids
        ),
    )
    return alert_ids


def run_spike_check(engine: Engine, today: date) -> tuple[list[int], list[int]]:
    """Detect the spikes of the last finished month and alert affected owners, in one
    transaction. Returns the new spike ids and new alert ids.

    Only the latest month is checked, so turning this on never emails about old
    spikes; :func:`backfill_spikes` fills in history without alerts.
    """
    with engine.begin() as conn:
        spike_ids = detect_spikes(conn, last_finished_month(today))
        alert_ids = create_spike_alerts(conn, spike_ids)
    get_cache().bump_version()  # lookups list recent spikes
    log.info("Spike check: %d new spikes, %d alerts", len(spike_ids), len(alert_ids))
    return spike_ids, alert_ids


def backfill_spikes(engine: Engine, today: date, months: int) -> int:
    """Store the spikes of the ``months`` months before the last finished one,
    without alerting anyone. Returns how many new spikes were stored."""
    latest = last_finished_month(today)
    stored = 0
    for back in range(1, months + 1):
        with engine.begin() as conn:
            stored += len(detect_spikes(conn, add_months(latest, -back)))
    return stored


def send_spike_alert(engine: Engine, alert_id: int, sender: EmailSender) -> AlertOutcome:
    """Email the owner about this spike and any others of the vehicle still waiting,
    unless that already happened."""
    with Session(engine) as session, session.begin():
        vehicle = session.scalars(
            select(Vehicle)
            .join(VehicleSpikeAlert, VehicleSpikeAlert.vehicle_id == Vehicle.id)
            .where(VehicleSpikeAlert.id == alert_id)
            .with_for_update(of=Vehicle)
        ).one_or_none()
        if vehicle is None:
            return AlertOutcome.GONE
        trigger = session.get_one(VehicleSpikeAlert, alert_id)
        if trigger.notified_at is not None:
            return AlertOutcome.ALREADY_SENT
        waiting = session.execute(
            select(VehicleSpikeAlert, ComplaintSpike)
            .join(ComplaintSpike, ComplaintSpike.id == VehicleSpikeAlert.spike_id)
            .where(
                VehicleSpikeAlert.vehicle_id == vehicle.id,
                VehicleSpikeAlert.notified_at.is_(None),
            )
            .order_by(ComplaintSpike.period, ComplaintSpike.count.desc(), ComplaintSpike.id)
        ).all()
        user = session.get_one(User, vehicle.user_id)
        if not wants_email(user, "spikes"):
            for alert, _ in waiting:
                alert.notified_at = func.now()
            return AlertOutcome.MUTED
        sender.send(build_spike_email(user, vehicle, [spike for _, spike in waiting]))
        log.info("Sent a spike alert for vehicle %d (%d spikes)", vehicle.id, len(waiting))
        for alert, _ in waiting:
            alert.notified_at = func.now()
    return AlertOutcome.SENT


def _describe(spike: ComplaintSpike) -> list[str]:
    lines = [
        f"{spike.system}: {spike.count} complaints in {spike.period.strftime('%B %Y')}, "
        f"against a usual {spike.baseline_mean:.1f} a month over the previous "
        f"{BASELINE_MONTHS} months."
    ]
    if spike.limited_history:
        lines.append(f"  {LIMITED_HISTORY_NOTE}")
    return lines


def build_spike_email(
    user: User, vehicle: Vehicle, spikes: Sequence[ComplaintSpike]
) -> EmailMessage:
    """A plain-text early warning listing complaint spikes for one vehicle."""
    if not spikes:
        raise ValueError("No spikes to send.")
    name = vehicle_name(vehicle)
    subject = f"Complaints rising for your {name}"
    if len(spikes) == 1:
        subject += f": {spikes[0].system}"
    lines = [
        f"Owners of the same model and year as your {name} have been filing more "
        "complaints than usual with NHTSA (the US safety regulator) about:",
        "",
    ]
    for spike in spikes:
        lines += [*_describe(spike), ""]
    lines += [
        "This is a rise in reports, not a confirmed defect. NHTSA doesn't verify owner "
        "complaints. A rise like this sometimes comes before an investigation or a "
        "recall, and sometimes comes to nothing.",
        "",
        f"To read the complaints, search for your vehicle at {NHTSA_SEARCH_URL}",
        "",
        "If you notice a problem with your car, have it checked by a mechanic or dealer.",
        "",
        "Car Ownership Hub",
    ]
    message = EmailMessage()
    message["To"] = user.email
    message["Subject"] = subject
    message.set_content("\n".join(lines))
    return message
