import threading
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session

from carhub.models import Job
from carhub.worker import queue

LEASES = {"demo": timedelta(minutes=5)}


def job_row(session: Session, job_id: int) -> Job:
    session.expire_all()
    job = session.get(Job, job_id)
    assert job is not None
    return job


def add(engine: Engine, job_type: str = "demo", **kwargs: object) -> int:
    with engine.begin() as conn:
        job_id = queue.enqueue(conn, job_type, {"n": 1}, **kwargs)  # type: ignore[arg-type]
    assert job_id is not None
    return job_id


def test_claim_marks_the_job_running_with_a_lease(engine: Engine, session: Session) -> None:
    job_id = add(engine)

    claimed = queue.claim(engine, "w1", LEASES)

    assert claimed is not None
    assert (claimed.id, claimed.type, claimed.payload, claimed.attempts) == (
        job_id,
        "demo",
        {"n": 1},
        1,
    )
    row = job_row(session, job_id)
    assert row.status == "running"
    assert row.locked_by == "w1"
    assert row.locked_until is not None
    lease = row.locked_until - datetime.now(UTC)
    assert timedelta(minutes=4) < lease <= timedelta(minutes=5)
    assert queue.claim(engine, "w2", LEASES) is None


def test_claim_uses_the_lease_of_the_job_type(engine: Engine, session: Session) -> None:
    job_id = add(engine, "slow")

    queue.claim(engine, "w1", {"slow": timedelta(hours=2), "demo": timedelta(seconds=1)})

    locked_until = job_row(session, job_id).locked_until
    assert locked_until is not None
    assert locked_until - datetime.now(UTC) > timedelta(minutes=110)


def test_claim_skips_jobs_not_yet_due_and_types_it_cannot_run(engine: Engine) -> None:
    add(engine, run_after=datetime.now(UTC) + timedelta(hours=1))
    add(engine, "other")

    assert queue.claim(engine, "w1", LEASES) is None
    assert queue.claim(engine, "w1", {}) is None


def test_claim_takes_the_oldest_due_job_first(engine: Engine) -> None:
    later = add(engine, run_after=datetime.now(UTC) - timedelta(minutes=1))
    earlier = add(engine, run_after=datetime.now(UTC) - timedelta(minutes=5))

    first = queue.claim(engine, "w1", LEASES)
    second = queue.claim(engine, "w1", LEASES)

    assert first is not None
    assert second is not None
    assert [first.id, second.id] == [earlier, later]


def test_concurrent_workers_never_claim_the_same_job(engine: Engine) -> None:
    with engine.begin() as conn:
        queue.enqueue_many(conn, [queue.NewJob("demo", {"n": n}) for n in range(40)])
    claims: Counter[int] = Counter()
    lock = threading.Lock()
    start = threading.Barrier(4)

    def work(name: str) -> None:
        start.wait()
        while (job := queue.claim(engine, name, LEASES)) is not None:
            with lock:
                claims[job.id] += 1

    threads = [threading.Thread(target=work, args=(f"w{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(claims) == 40
    assert set(claims.values()) == {1}


def test_dedupe_key_allows_one_active_job_at_a_time(engine: Engine) -> None:
    first = add(engine, dedupe_key="k")
    with engine.begin() as conn:
        assert queue.enqueue(conn, "demo", dedupe_key="k") is None

    claimed = queue.claim(engine, "w1", LEASES)
    assert claimed is not None
    with engine.begin() as conn:
        assert queue.enqueue(conn, "demo", dedupe_key="k") is None  # still running
    queue.complete(engine, claimed)

    assert add(engine, dedupe_key="k") != first


def test_jobs_from_a_rolled_back_transaction_are_never_queued(
    engine: Engine, session: Session
) -> None:
    def enqueue_then_fail() -> None:
        with engine.begin() as conn:
            queue.enqueue(conn, "demo")
            raise RuntimeError

    with pytest.raises(RuntimeError):
        enqueue_then_fail()

    assert session.scalars(select(Job)).all() == []


def test_complete_marks_the_job_done(engine: Engine, session: Session) -> None:
    job_id = add(engine)
    claimed = queue.claim(engine, "w1", LEASES)
    assert claimed is not None

    assert queue.complete(engine, claimed)

    row = job_row(session, job_id)
    assert (row.status, row.locked_by, row.locked_until) == ("done", None, None)
    assert row.finished_at is not None


def test_a_worker_cannot_finish_a_job_it_no_longer_owns(engine: Engine, session: Session) -> None:
    job_id = add(engine)
    stale = queue.claim(engine, "w1", LEASES)
    assert stale is not None
    expire_lease(engine, job_id)
    queue.release_expired(engine)
    fresh = queue.claim(engine, "w2", LEASES)
    assert fresh is not None

    assert not queue.complete(engine, stale)
    assert queue.fail(engine, stale, "late") is None
    assert job_row(session, job_id).locked_by == "w2"


def test_failed_attempt_is_retried_after_a_backoff(engine: Engine, session: Session) -> None:
    job_id = add(engine)
    claimed = queue.claim(engine, "w1", LEASES)
    assert claimed is not None

    assert queue.fail(engine, claimed, "boom") == "queued"

    row = job_row(session, job_id)
    assert (row.status, row.last_error, row.attempts, row.locked_by) == (
        "queued",
        "boom",
        1,
        None,
    )
    wait = row.run_after - datetime.now(UTC)
    assert timedelta(seconds=20) < wait <= timedelta(seconds=30)
    assert queue.claim(engine, "w1", LEASES) is None  # not due yet


def test_job_fails_for_good_after_its_last_attempt(engine: Engine, session: Session) -> None:
    job_id = add(engine, max_attempts=2)
    for expected in ("queued", "failed"):
        claimed = queue.claim(engine, "w1", LEASES)
        assert claimed is not None
        assert queue.fail(engine, claimed, "boom") == expected
        make_due(engine, job_id)

    row = job_row(session, job_id)
    assert (row.status, row.attempts) == ("failed", 2)
    assert row.finished_at is not None
    assert queue.claim(engine, "w1", LEASES) is None


def test_permanent_failure_is_not_retried(engine: Engine, session: Session) -> None:
    job_id = add(engine)
    claimed = queue.claim(engine, "w1", LEASES)
    assert claimed is not None

    assert queue.fail(engine, claimed, "bad payload", permanent=True) == "failed"
    assert job_row(session, job_id).attempts == 1


def test_backoff_doubles_up_to_a_cap() -> None:
    delays = [queue.backoff_delay(n, jitter=0) for n in (1, 2, 3, 4)]
    assert delays == [timedelta(seconds=s) for s in (30, 60, 120, 240)]
    assert queue.backoff_delay(50, jitter=0) == timedelta(hours=1)
    assert queue.backoff_delay(1, jitter=0.2) == timedelta(seconds=24)
    for _ in range(50):
        assert timedelta(seconds=24) <= queue.backoff_delay(1) <= timedelta(seconds=30)


def test_expired_leases_are_released(engine: Engine, session: Session) -> None:
    retry_id = add(engine)
    last_try_id = add(engine, max_attempts=1)
    healthy_id = add(engine)
    for _ in range(3):
        assert queue.claim(engine, "w1", LEASES) is not None
    expire_lease(engine, retry_id)
    expire_lease(engine, last_try_id)

    assert queue.release_expired(engine) == 2

    assert job_row(session, retry_id).status == "queued"
    assert job_row(session, last_try_id).status == "failed"
    assert job_row(session, healthy_id).status == "running"
    assert "Lease expired" in (job_row(session, retry_id).last_error or "")


def expire_lease(engine: Engine, job_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(locked_until=text("now() - interval '1 second'"))
        )


def make_due(engine: Engine, job_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(update(Job).where(Job.id == job_id).values(run_after=text("now()")))
