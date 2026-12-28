from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from carhub.models import Job
from carhub.worker import queue
from carhub.worker.schedule import INGEST_SCHEDULE, ScheduledJob, enqueue_due, stale_after

DAILY = ScheduledJob("refresh", "demo", timedelta(days=1), {"what": "all"})


def scheduled(session: Session) -> list[Job]:
    session.expire_all()
    return list(session.scalars(select(Job).order_by(Job.id)))


def run_due(engine: Engine) -> list[int]:
    with engine.begin() as conn:
        return enqueue_due(conn, [DAILY])


def finish(engine: Engine) -> None:
    claimed = queue.claim(engine, "w1", {"demo": timedelta(minutes=1)})
    assert claimed is not None
    queue.complete(engine, claimed)


def test_a_job_that_never_ran_is_queued_now(engine: Engine, session: Session) -> None:
    assert len(run_due(engine)) == 1

    [job] = scheduled(session)
    assert (job.type, job.payload, job.dedupe_key) == ("demo", {"what": "all"}, "schedule:refresh")
    assert abs(job.run_after - datetime.now(UTC)) < timedelta(seconds=5)


def test_only_one_run_is_pending_at_a_time(engine: Engine, session: Session) -> None:
    run_due(engine)
    assert run_due(engine) == []
    assert run_due(engine) == []
    assert len(scheduled(session)) == 1


def test_next_run_is_one_interval_after_the_last(engine: Engine, session: Session) -> None:
    run_due(engine)
    first_due = scheduled(session)[0].run_after
    finish(engine)

    run_due(engine)

    assert scheduled(session)[1].run_after == first_due + timedelta(days=1)


def test_missed_runs_after_downtime_happen_once_now(engine: Engine, session: Session) -> None:
    run_due(engine)
    finish(engine)
    with engine.begin() as conn:
        conn.execute(update(Job).values(run_after=datetime.now(UTC) - timedelta(days=9)))

    run_due(engine)

    latest = scheduled(session)[-1]
    assert abs(latest.run_after - datetime.now(UTC)) < timedelta(seconds=5)
    assert run_due(engine) == []


def test_manufacturer_communications_are_ingested_weekly() -> None:
    [item] = [i for i in INGEST_SCHEDULE if i.name == "nhtsa-communications"]

    assert (item.type, item.every, item.payload) == (
        "ingest",
        timedelta(days=7),
        {"pipeline": "nhtsa-communications"},
    )
    assert stale_after()["nhtsa_communications"] == timedelta(days=14)
