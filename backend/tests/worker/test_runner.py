import threading
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from carhub.models import IngestionRun, Job
from carhub.pipeline import registry
from carhub.pipeline.runs import RunStats
from carhub.worker import queue
from carhub.worker.__main__ import main
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Handler, JobContext, PermanentJobError, Worker
from carhub.worker.schedule import ScheduledJob

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def jobs(session: Session) -> list[Job]:
    session.expire_all()
    return list(session.scalars(select(Job).order_by(Job.id)))


def queue_job(engine: Engine, job_type: str, payload: dict[str, object] | None = None) -> int:
    with engine.begin() as conn:
        job_id = queue.enqueue(conn, job_type, payload)
    assert job_id is not None
    return job_id


def worker(engine: Engine, **handlers: Handler) -> Worker:
    return Worker(engine, handlers, worker_id="test-worker", poll_interval=0.01)


def test_run_once_runs_the_handler_and_marks_the_job_done(engine: Engine, session: Session) -> None:
    seen: list[dict[str, object]] = []
    queue_job(engine, "demo", {"n": 7})

    ran = worker(engine, demo=Handler(lambda ctx: seen.append(ctx.job.payload))).run_once()

    assert ran
    assert seen == [{"n": 7}]
    assert [j.status for j in jobs(session)] == ["done"]


def test_run_once_with_nothing_to_do(engine: Engine) -> None:
    assert not worker(engine, demo=Handler(lambda ctx: None)).run_once()


def test_handler_error_is_recorded_and_retried(engine: Engine, session: Session) -> None:
    def broken(ctx: JobContext) -> None:
        raise ConnectionError("SMTP server went away")

    queue_job(engine, "demo")
    worker(engine, demo=Handler(broken)).run_once()

    [job] = jobs(session)
    assert job.status == "queued"
    assert job.last_error == "ConnectionError: SMTP server went away"


def test_permanent_error_is_not_retried(engine: Engine, session: Session) -> None:
    def invalid(ctx: JobContext) -> None:
        raise PermanentJobError("no such thing")

    queue_job(engine, "demo")
    worker(engine, demo=Handler(invalid)).run_once()

    assert [j.status for j in jobs(session)] == ["failed"]


def test_schedule_needs_a_handler_for_each_job_type(engine: Engine) -> None:
    with pytest.raises(ValueError, match="without a handler"):
        Worker(engine, {}, schedule=[ScheduledJob("x", "demo", timedelta(days=1))])


def test_housekeeping_schedules_jobs_releases_leases_and_prunes(
    engine: Engine, session: Session
) -> None:
    stuck = queue_job(engine, "demo")
    queue.claim(engine, "dead-worker", {"demo": timedelta(minutes=1)})
    old_done = queue_job(engine, "demo")
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE jobs SET locked_until = now() - interval '1 minute' WHERE id = :id"),
            {"id": stuck},
        )
        conn.execute(
            text(
                "UPDATE jobs SET status = 'done', finished_at = now() - interval '31 days' "
                "WHERE id = :id"
            ),
            {"id": old_done},
        )
    w = Worker(
        engine,
        {"demo": Handler(lambda ctx: None)},
        schedule=[ScheduledJob("nightly", "demo", timedelta(days=1))],
    )

    w.housekeeping()

    remaining = {j.id: j for j in jobs(session)}
    assert old_done not in remaining
    assert remaining[stuck].status == "queued"
    assert [j.dedupe_key for j in remaining.values() if j.id != stuck] == ["schedule:nightly"]


def test_run_loop_works_until_stopped(engine: Engine, session: Session) -> None:
    stop = threading.Event()
    done = threading.Event()

    def last(ctx: JobContext) -> None:
        done.set()

    queue_job(engine, "demo")
    queue_job(engine, "demo")
    queue_job(engine, "last")
    w = worker(engine, demo=Handler(lambda ctx: None), last=Handler(last))
    thread = threading.Thread(target=w.run, args=(stop,))
    thread.start()
    assert done.wait(timeout=10)
    stop.set()
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert [j.status for j in jobs(session)] == ["done", "done", "done"]


def test_ingest_job_runs_the_named_pipeline(
    engine: Engine, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from carhub.pipeline import tc_recalls

    # Load the bundled sample instead of downloading the real file.
    def run_sample(e: Engine, file: Path | None) -> RunStats:
        assert file is None
        return tc_recalls.run(e, FIXTURES / "tc_recalls_sample.csv")

    monkeypatch.setitem(registry.PIPELINES, "tc-recalls", run_sample)
    queue_job(engine, "ingest", {"pipeline": "tc-recalls"})

    Worker(engine, default_handlers()).run_once()

    assert [j.status for j in jobs(session)] == ["done"]
    runs = session.scalars(select(IngestionRun)).all()
    assert [(r.source, r.status) for r in runs] == [("tc_recalls", "succeeded")]


def test_ingest_job_with_unknown_pipeline_fails_without_retrying(
    engine: Engine, session: Session
) -> None:
    queue_job(engine, "ingest", {"pipeline": "nope"})

    Worker(engine, default_handlers()).run_once()

    [job] = jobs(session)
    assert job.status == "failed"
    assert job.last_error == "InvalidJobError: Unknown pipeline 'nope'"


def test_cli_queues_jobs(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["ingest", "tc-recalls"]) == 0
    assert main(["enqueue", "ingest", "--payload", '{"pipeline": "nhtsa-recalls"}']) == 0

    assert [(j.type, j.payload) for j in jobs(session)] == [
        ("ingest", {"pipeline": "tc-recalls"}),
        ("ingest", {"pipeline": "nhtsa-recalls"}),
    ]
    assert "queued job" in capsys.readouterr().out
