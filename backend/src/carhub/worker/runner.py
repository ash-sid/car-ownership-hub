"""The worker loop: claim a job, run its handler, record the outcome, repeat."""

import logging
import os
import socket
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Engine, text

from carhub.worker import queue
from carhub.worker.schedule import ScheduledJob, enqueue_due

log = logging.getLogger(__name__)

# Finished jobs are kept this long for inspection, then deleted. Failed jobs are kept
# until someone looks at them.
DONE_RETENTION = timedelta(days=30)


class PermanentJobError(Exception):
    """Raised by a handler when retrying can't help (e.g. a malformed payload)."""


@dataclass(frozen=True, slots=True)
class JobContext:
    """What a handler gets: the claimed job and the worker's shared resources."""

    engine: Engine
    job: queue.ClaimedJob


@dataclass(frozen=True, slots=True)
class Handler:
    """How to run one job type.

    ``lease`` is how long a job may run before it's considered abandoned and handed to
    another worker. Make it comfortably longer than the slowest expected run.
    """

    run: Callable[[JobContext], None]
    lease: timedelta = queue.DEFAULT_LEASE


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class Worker:
    """Runs jobs of the types in ``handlers`` until stopped.

    Several workers (threads, processes or machines) can share one database: the
    claim query makes sure each job goes to exactly one of them at a time.
    """

    def __init__(
        self,
        engine: Engine,
        handlers: Mapping[str, Handler],
        *,
        schedule: Sequence[ScheduledJob] = (),
        worker_id: str | None = None,
        poll_interval: float = 2.0,
        housekeeping_interval: float = 60.0,
    ) -> None:
        unknown = {item.type for item in schedule} - set(handlers)
        if unknown:
            raise ValueError(f"Scheduled job types without a handler: {sorted(unknown)}")
        self.engine = engine
        self.handlers = dict(handlers)
        self.schedule = tuple(schedule)
        self.worker_id = worker_id or default_worker_id()
        self.poll_interval = poll_interval
        self.housekeeping_interval = housekeeping_interval
        self._leases = {job_type: h.lease for job_type, h in self.handlers.items()}
        self._next_housekeeping = 0.0

    def run_once(self) -> bool:
        """Claim and run one due job. Returns False if there was nothing to do."""
        job = queue.claim(self.engine, self.worker_id, self._leases)
        if job is None:
            return False
        handler = self.handlers[job.type]
        log.info("Running job %d (%s), attempt %d", job.id, job.type, job.attempts)
        started = time.monotonic()
        try:
            handler.run(JobContext(engine=self.engine, job=job))
        except Exception as exc:
            status = queue.fail(
                self.engine,
                job,
                f"{type(exc).__name__}: {exc}",
                permanent=isinstance(exc, PermanentJobError),
            )
            log.exception("Job %d (%s) failed; now %s", job.id, job.type, status or "not ours")
            return True
        if queue.complete(self.engine, job):
            log.info("Job %d (%s) done in %.1fs", job.id, job.type, time.monotonic() - started)
        else:
            log.warning("Job %d finished after its lease ran out; another worker owns it", job.id)
        return True

    def housekeeping(self) -> None:
        """Release abandoned jobs, queue scheduled runs and delete old finished jobs."""
        released = queue.release_expired(self.engine)
        if released:
            log.warning("Released %d jobs whose lease ran out", released)
        with self.engine.begin() as conn:
            if self.schedule:
                for job_id in enqueue_due(conn, self.schedule):
                    log.info("Scheduled job %d", job_id)
            conn.execute(
                text(
                    "DELETE FROM jobs WHERE status = 'done' "
                    "AND finished_at < now() - make_interval(secs => :keep)"
                ),
                {"keep": DONE_RETENTION.total_seconds()},
            )

    def run(self, stop: threading.Event) -> None:
        """Work until ``stop`` is set. A job that has started is allowed to finish."""
        log.info("Worker %s started; job types: %s", self.worker_id, ", ".join(self.handlers))
        while not stop.is_set():
            try:
                if time.monotonic() >= self._next_housekeeping:
                    self.housekeeping()
                    self._next_housekeeping = time.monotonic() + self.housekeeping_interval
                if self.run_once():
                    continue
            except Exception:
                # Typically the database is unreachable; keep trying rather than exit.
                log.exception("Worker loop error")
            stop.wait(self.poll_interval)
        log.info("Worker %s stopped", self.worker_id)
