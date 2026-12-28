"""The daily data-quality check: stale ingests and failed jobs reach the operator once."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from carhub.models import DataQualityAlert, IngestionRun, Job
from carhub.services import data_quality
from carhub.worker import queue
from carhub.worker.handlers import default_handlers
from carhub.worker.schedule import ALERT_SCHEDULE, stale_after
from tests.fakes import FakeSender

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
DAY = timedelta(days=1)
EXPECTED = {"tc_recalls": 2 * DAY}
OPERATOR = "ops@example.com"


def add_run(engine: Engine, *, ended: datetime, status: str = "succeeded") -> None:
    with Session(engine) as session, session.begin():
        session.add(IngestionRun(source="tc_recalls", status=status, finished_at=ended))


def fail_a_job(engine: Engine, error: str = "boom") -> int:
    with engine.begin() as conn:
        job_id = queue.enqueue(conn, "ingest", {"pipeline": "x"})
        assert job_id is not None
        conn.execute(update(Job).where(Job.id == job_id).values(status="failed", last_error=error))
    return job_id


def check(
    engine: Engine, sender: FakeSender, *, alert_email: str | None = OPERATOR, now: datetime = NOW
) -> list[tuple[str, str]]:
    return data_quality.run_check(engine, now, sender, alert_email, EXPECTED)


def alerts(session: Session) -> list[tuple[str, str]]:
    session.expire_all()
    rows = session.scalars(select(DataQualityAlert).order_by(DataQualityAlert.id))
    return [(a.kind, a.subject) for a in rows]


def test_a_recent_run_raises_nothing(engine: Engine, session: Session) -> None:
    add_run(engine, ended=NOW - timedelta(hours=47))
    sender = FakeSender()

    assert check(engine, sender) == []
    assert sender.sent == []
    assert alerts(session) == []


def test_a_stale_source_is_emailed_once(engine: Engine, session: Session) -> None:
    add_run(engine, ended=NOW - timedelta(days=3))
    sender = FakeSender()

    assert check(engine, sender) == [("stale_ingest", "tc_recalls")]
    assert check(engine, sender) == []

    [message] = sender.sent
    assert message["To"] == OPERATOR
    assert "tc_recalls" in message.get_body().get_content()  # type: ignore[union-attr]
    assert alerts(session) == [("stale_ingest", "tc_recalls")]


def test_recovery_clears_the_alert_so_a_relapse_alerts_again(
    engine: Engine, session: Session
) -> None:
    sender = FakeSender()
    add_run(engine, ended=NOW - timedelta(days=3))
    check(engine, sender)

    add_run(engine, ended=NOW - timedelta(hours=1))
    assert check(engine, sender) == []
    assert alerts(session) == []

    later = NOW + timedelta(days=3)
    assert check(engine, sender, now=later) == [("stale_ingest", "tc_recalls")]
    assert len(sender.sent) == 2


def test_a_source_that_only_ever_failed_is_stale(engine: Engine) -> None:
    add_run(engine, ended=NOW - timedelta(hours=1), status="failed")
    assert check(engine, FakeSender()) == [("stale_ingest", "tc_recalls")]


def test_a_source_that_never_ran_is_not_flagged(engine: Engine) -> None:
    assert check(engine, FakeSender()) == []


def test_a_failed_job_is_emailed_once_with_its_error(engine: Engine, session: Session) -> None:
    job_id = fail_a_job(engine, "SMTP exploded")
    sender = FakeSender()

    assert check(engine, sender) == [("failed_job", f"job:{job_id}")]
    assert check(engine, sender) == []

    [message] = sender.sent
    body = message.get_body().get_content()  # type: ignore[union-attr]
    assert "SMTP exploded" in body
    assert alerts(session) == [("failed_job", f"job:{job_id}")]


def test_several_new_problems_go_in_one_email(engine: Engine) -> None:
    add_run(engine, ended=NOW - timedelta(days=3))
    fail_a_job(engine)
    sender = FakeSender()

    assert len(check(engine, sender)) == 2
    assert len(sender.sent) == 1


def test_without_an_operator_address_it_records_but_sends_nothing(
    engine: Engine, session: Session
) -> None:
    fail_a_job(engine)
    sender = FakeSender()

    assert len(check(engine, sender, alert_email=None)) == 1
    assert check(engine, sender, alert_email=None) == []
    assert sender.sent == []
    assert len(alerts(session)) == 1


def test_nothing_is_stale_when_no_ingests_are_expected(engine: Engine) -> None:
    add_run(engine, ended=NOW - timedelta(days=30))
    assert data_quality.run_check(engine, NOW, FakeSender(), OPERATOR, {}) == []


def test_the_check_is_scheduled_daily_and_has_a_handler() -> None:
    [item] = [i for i in ALERT_SCHEDULE if i.name == "data-quality"]
    assert (item.type, item.every) == (data_quality.CHECK_DATA_QUALITY, DAY)
    assert data_quality.CHECK_DATA_QUALITY in default_handlers(FakeSender())  # type: ignore[arg-type]
    assert data_quality.CHECK_DATA_QUALITY in default_handlers(None)  # logs only


def test_stale_after_is_twice_each_ingest_interval() -> None:
    expected = stale_after()
    assert expected["tc_recalls"] == 2 * DAY
    assert expected["nhtsa_recalls"] == 2 * DAY
    assert expected["nhtsa_complaints"] == 14 * DAY
    assert expected["nhtsa_communications"] == 14 * DAY


@pytest.mark.parametrize("scheduled", [True, False])
def test_the_handler_skips_stale_checks_unless_ingests_are_scheduled(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, scheduled: bool
) -> None:
    from carhub.config import get_settings
    from carhub.worker.runner import JobContext

    monkeypatch.setenv("SCHEDULED_INGEST", str(scheduled).lower())
    monkeypatch.setenv("ALERT_EMAIL", OPERATOR)
    get_settings.cache_clear()
    try:
        add_run(engine, ended=datetime.now(UTC) - timedelta(days=30))
        sender = FakeSender()
        handler = default_handlers(sender)[data_quality.CHECK_DATA_QUALITY]  # type: ignore[arg-type]
        with engine.begin() as conn:
            job_id = queue.enqueue(conn, data_quality.CHECK_DATA_QUALITY)
        claimed = queue.claim(engine, "w1", {data_quality.CHECK_DATA_QUALITY: timedelta(minutes=5)})
        assert claimed is not None
        assert claimed.id == job_id
        handler.run(JobContext(engine=engine, job=claimed))
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert len(sender.sent) == (1 if scheduled else 0)


def fail_notification(
    engine: Engine, *, job_type: str = "notify_recall", key: str = "k1", ago: timedelta = DAY
) -> int:
    with engine.begin() as conn:
        job_id = queue.enqueue(conn, job_type, {"match_id": 1}, dedupe_key=key)
        assert job_id is not None
        conn.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status="failed",
                attempts=10,
                finished_at=datetime.now(UTC) - ago,
                last_error="smtp down",
            )
        )
    return job_id


def job_state(session: Session, job_id: int) -> tuple[str, int]:
    session.expire_all()
    job = session.get_one(Job, job_id)
    return job.status, job.attempts


def test_a_recently_failed_email_job_gets_another_round(engine: Engine, session: Session) -> None:
    jobs = [
        fail_notification(engine, job_type=t, key=t)
        for t in ("notify_recall", "notify_service_reminder", "notify_complaint_spike")
    ]

    assert data_quality.requeue_failed_notifications(engine) == 3

    assert [job_state(session, j) for j in jobs] == [("queued", 0)] * 3


def test_an_old_failure_and_other_job_types_are_left_alone(
    engine: Engine, session: Session
) -> None:
    old = fail_notification(engine, key="old", ago=timedelta(days=4))
    ingest = fail_notification(engine, job_type="ingest", key="ingest")

    assert data_quality.requeue_failed_notifications(engine) == 0

    assert job_state(session, old)[0] == "failed"
    assert job_state(session, ingest)[0] == "failed"


def test_a_failed_job_is_not_requeued_beside_a_live_one_with_its_key(
    engine: Engine, session: Session
) -> None:
    failed = fail_notification(engine, key="same")
    with engine.begin() as conn:
        assert queue.enqueue(conn, "notify_recall", {"match_id": 1}, dedupe_key="same")

    assert data_quality.requeue_failed_notifications(engine) == 0

    assert job_state(session, failed)[0] == "failed"
