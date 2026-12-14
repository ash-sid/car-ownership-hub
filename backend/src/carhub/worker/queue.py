"""A job queue on a Postgres table.

Life of a job::

    queued --claim--> running --complete--> done
                         |
                         +--fail--> queued (run_after = now + backoff)  while attempts remain
                         +--fail--> failed                              once they run out

Claiming uses ``SELECT ... FOR UPDATE SKIP LOCKED`` inside a short transaction that
also marks the job ``running`` with a lease (``locked_until``). The row lock is
released as soon as the claim commits, so a slow job never holds a transaction open.
If a worker dies mid-job, :func:`release_expired` puts the job back in the queue once
its lease runs out. That means a job can run more than once, so every handler must be
idempotent.
"""

import json
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from carhub.models import Job

__all__ = [
    "BACKOFF_BASE",
    "BACKOFF_CAP",
    "DEFAULT_LEASE",
    "ClaimedJob",
    "NewJob",
    "backoff_delay",
    "claim",
    "complete",
    "enqueue",
    "enqueue_many",
    "fail",
    "release_expired",
]

DEFAULT_LEASE = timedelta(minutes=5)
BACKOFF_BASE = timedelta(seconds=30)
BACKOFF_CAP = timedelta(hours=1)
_MAX_ERROR_LENGTH = 4000

# Matches the partial unique index uq_jobs_dedupe_key_active.
_ACTIVE = text("status IN ('queued', 'running')")


@dataclass(frozen=True, slots=True)
class NewJob:
    """A job to add to the queue."""

    type: str
    payload: Mapping[str, Any] | None = None
    dedupe_key: str | None = None
    run_after: datetime | None = None
    max_attempts: int = 5


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    """A job a worker has claimed and now owns until its lease runs out."""

    id: int
    type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    locked_by: str


def enqueue_many(conn: Connection | Session, jobs: Iterable[NewJob]) -> list[int]:
    """Add jobs in the caller's transaction. Returns the ids of the jobs added.

    A job whose ``dedupe_key`` is already held by a queued or running job is skipped.
    Because this runs in the caller's transaction, a job is queued if and only if the
    work that created it commits (no job for a rolled-back change, and no change
    without its job).
    """
    rows = [
        {
            "type": job.type,
            "payload": dict(job.payload or {}),
            "dedupe_key": job.dedupe_key,
            "max_attempts": job.max_attempts,
            **({"run_after": job.run_after} if job.run_after else {}),
        }
        for job in jobs
    ]
    if not rows:
        return []
    ids: list[int] = []
    # Rows with and without run_after have different column sets; insert them apart.
    for group in (
        [r for r in rows if "run_after" in r],
        [r for r in rows if "run_after" not in r],
    ):
        if group:
            statement = (
                pg_insert(Job)
                .values(group)
                .on_conflict_do_nothing(index_elements=["dedupe_key"], index_where=_ACTIVE)
                .returning(Job.id)
            )
            ids.extend(conn.execute(statement).scalars())
    return ids


def enqueue(
    conn: Connection | Session,
    job_type: str,
    payload: Mapping[str, Any] | None = None,
    *,
    dedupe_key: str | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 5,
) -> int | None:
    """Add one job. Returns its id, or None if ``dedupe_key`` is already active."""
    ids = enqueue_many(
        conn,
        [
            NewJob(
                type=job_type,
                payload=payload,
                dedupe_key=dedupe_key,
                run_after=run_after,
                max_attempts=max_attempts,
            )
        ],
    )
    return ids[0] if ids else None


_CLAIM = text(
    """
    WITH next AS (
        SELECT id
        FROM jobs
        WHERE status = 'queued' AND run_after <= now() AND type = ANY(:types)
        ORDER BY run_after, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    UPDATE jobs j
    SET status = 'running',
        attempts = j.attempts + 1,
        locked_by = :worker,
        locked_until = now() + make_interval(
            secs => coalesce((CAST(:leases AS jsonb) ->> j.type)::float, :default_lease)
        )
    FROM next
    WHERE j.id = next.id
    RETURNING j.id, j.type, j.payload, j.attempts, j.max_attempts
    """
)


def claim(
    engine: Engine,
    worker_id: str,
    leases: Mapping[str, timedelta],
    *,
    default_lease: timedelta = DEFAULT_LEASE,
) -> ClaimedJob | None:
    """Claim the next due job of one of the types in ``leases``, or return None.

    ``leases`` maps each job type this worker can run to how long it may take before
    the job is considered abandoned.
    """
    if not leases:
        return None
    params = {
        "types": list(leases),
        "worker": worker_id,
        "leases": json.dumps({t: lease.total_seconds() for t, lease in leases.items()}),
        "default_lease": default_lease.total_seconds(),
    }
    with engine.begin() as conn:
        row = conn.execute(_CLAIM, params).one_or_none()
    if row is None:
        return None
    return ClaimedJob(
        id=row.id,
        type=row.type,
        payload=row.payload,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        locked_by=worker_id,
    )


def complete(engine: Engine, job: ClaimedJob) -> bool:
    """Mark a claimed job done. Returns False if this worker no longer owns it
    (its lease ran out and it was handed to someone else)."""
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
                UPDATE jobs
                SET status = 'done', finished_at = now(), locked_by = NULL,
                    locked_until = NULL, last_error = NULL
                WHERE id = :id AND status = 'running' AND locked_by = :worker
                """
            ),
            {"id": job.id, "worker": job.locked_by},
        )
    return result.rowcount == 1


def backoff_delay(attempts: int, *, jitter: float | None = None) -> timedelta:
    """Delay before retry number ``attempts`` (1-based): 30 s, 1 min, 2 min, ... capped
    at an hour, less up to 20% random jitter so failed jobs don't retry in lockstep."""
    exponent = min(max(attempts - 1, 0), 20)
    delay = min(BACKOFF_BASE * (2**exponent), BACKOFF_CAP)
    factor: float = 1 - (random.uniform(0, 0.2) if jitter is None else jitter)  # noqa: S311
    result: timedelta = delay * factor
    return result


def fail(engine: Engine, job: ClaimedJob, error: str, *, permanent: bool = False) -> str | None:
    """Record a failed attempt: requeue with backoff, or mark ``failed`` once the job
    has used all its attempts (or straight away if ``permanent``). Returns the new
    status, or None if this worker no longer owns the job."""
    retry = not permanent and job.attempts < job.max_attempts
    delay = backoff_delay(job.attempts) if retry else timedelta(0)
    with engine.begin() as conn:
        status: str | None = conn.execute(
            text(
                """
                UPDATE jobs
                SET status = CASE WHEN :retry THEN 'queued' ELSE 'failed' END,
                    run_after = now() + make_interval(secs => :delay),
                    finished_at = CASE WHEN :retry THEN NULL ELSE now() END,
                    locked_by = NULL,
                    locked_until = NULL,
                    last_error = :error
                WHERE id = :id AND status = 'running' AND locked_by = :worker
                RETURNING status
                """
            ),
            {
                "id": job.id,
                "worker": job.locked_by,
                "retry": retry,
                "delay": delay.total_seconds(),
                "error": error[:_MAX_ERROR_LENGTH],
            },
        ).scalar_one_or_none()
    return status


def release_expired(engine: Engine) -> int:
    """Hand back running jobs whose lease has run out (their worker probably died).

    Each one counts as a failed attempt: it is requeued, or marked ``failed`` if it
    has no attempts left. Returns how many jobs were released.
    """
    with engine.begin() as conn:
        result = conn.execute(
            text(
                """
                UPDATE jobs
                SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
                    finished_at = CASE WHEN attempts >= max_attempts THEN now() END,
                    run_after = now(),
                    locked_by = NULL,
                    locked_until = NULL,
                    last_error = 'Lease expired before the job finished (worker stopped?)'
                WHERE status = 'running' AND locked_until < now()
                """
            )
        )
    return result.rowcount
