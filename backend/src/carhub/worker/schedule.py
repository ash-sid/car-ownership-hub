"""Recurring jobs.

Each scheduled job has one ``dedupe_key`` (``schedule:<name>``), so at most one run of
it is queued or running at a time, however many workers check the schedule. The next
run is due one interval after the previous run was due. After downtime, a missed run
happens once, straight away, instead of once per missed interval.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import Connection, text

from carhub.pipeline import nhtsa_communications, nhtsa_complaints, nhtsa_recalls, tc_recalls
from carhub.services.data_quality import CHECK_DATA_QUALITY
from carhub.services.reminders import CHECK_SERVICE_REMINDERS
from carhub.services.spikes import DETECT_COMPLAINT_SPIKES
from carhub.worker.queue import NewJob, enqueue_many


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    name: str
    type: str
    every: timedelta
    payload: Mapping[str, Any] = field(default_factory=dict)
    max_attempts: int = 5

    @property
    def dedupe_key(self) -> str:
        return f"schedule:{self.name}"


# Recalls change daily; the complaints and manufacturer-communication files are large
# (hundreds of MB), so weekly.
INGEST_SCHEDULE: tuple[ScheduledJob, ...] = (
    ScheduledJob("tc-recalls", "ingest", timedelta(days=1), {"pipeline": "tc-recalls"}, 3),
    ScheduledJob("nhtsa-recalls", "ingest", timedelta(days=1), {"pipeline": "nhtsa-recalls"}, 3),
    ScheduledJob(
        "nhtsa-complaints", "ingest", timedelta(days=7), {"pipeline": "nhtsa-complaints"}, 3
    ),
    ScheduledJob(
        "nhtsa-communications",
        "ingest",
        timedelta(days=7),
        {"pipeline": "nhtsa-communications"},
        3,
    ),
)

# Owner alerts that run whether or not ingests are scheduled.
ALERT_SCHEDULE: tuple[ScheduledJob, ...] = (
    ScheduledJob("service-reminders", CHECK_SERVICE_REMINDERS, timedelta(days=1)),
    # Also queued after each complaints ingest; weekly in case ingests are off.
    ScheduledJob("complaint-spikes", DETECT_COMPLAINT_SPIKES, timedelta(days=7)),
    ScheduledJob("data-quality", CHECK_DATA_QUALITY, timedelta(days=1)),
)

# The ingestion_runs source each scheduled ingest records under.
_RUN_SOURCES = {
    "tc-recalls": tc_recalls.RUN_SOURCE,
    "nhtsa-recalls": nhtsa_recalls.RUN_SOURCE,
    "nhtsa-complaints": nhtsa_complaints.RUN_SOURCE,
    "nhtsa-communications": nhtsa_communications.RUN_SOURCE,
}


def stale_after() -> dict[str, timedelta]:
    """How long each scheduled ingest may go without succeeding: two of its intervals,
    so one missed or failed run doesn't raise an alert."""
    return {_RUN_SOURCES[item.name]: 2 * item.every for item in INGEST_SCHEDULE}


_NEXT_RUN = text(
    """
    SELECT greatest(max(run_after) + make_interval(secs => :every), now())
    FROM jobs
    WHERE dedupe_key = :key
    """
)


def enqueue_due(conn: Connection, schedule: Sequence[ScheduledJob]) -> list[int]:
    """Queue the next run of every scheduled job that has none pending.

    A job that has never run is queued to run now. Returns the ids of new jobs.
    """
    jobs = []
    for item in schedule:
        next_run = conn.execute(
            _NEXT_RUN, {"every": item.every.total_seconds(), "key": item.dedupe_key}
        ).scalar_one()
        jobs.append(
            NewJob(
                type=item.type,
                payload=item.payload,
                dedupe_key=item.dedupe_key,
                run_after=next_run,
                max_attempts=item.max_attempts,
            )
        )
    return enqueue_many(conn, jobs)
