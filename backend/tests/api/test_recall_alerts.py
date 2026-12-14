"""Recall alerts: queued with each new match, sent once per match, however often
jobs run."""

import os
import threading
import time
import uuid
from email.message import EmailMessage
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from carhub.config import Settings
from carhub.models import Job, VehicleRecallMatch
from carhub.pipeline import tc_recalls
from carhub.services import notifications
from carhub.services.email import SmtpEmailSender
from carhub.services.notifications import AlertOutcome
from carhub.worker import queue
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Worker

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
TC = FIXTURES / "tc_recalls_sample.csv"

Headers = dict[str, str]


class FakeSender:
    """Records messages instead of sending them; can be told to fail or be slow."""

    def __init__(self, *, fail: int = 0, delay: float = 0.0) -> None:
        self.sent: list[EmailMessage] = []
        self.fail = fail
        self.delay = delay
        self._lock = threading.Lock()

    def send(self, message: EmailMessage) -> None:
        time.sleep(self.delay)
        with self._lock:
            if self.fail:
                self.fail -= 1
                raise ConnectionRefusedError("mail server down")
            self.sent.append(message)


def add_vehicle(
    api: TestClient, headers: Headers, year: int = 2021, nickname: str | None = None
) -> int:
    response = api.post(
        "/garage/vehicles",
        json={"make": "Honda", "model": "Civic", "year": year, "nickname": nickname},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def alert_jobs(session: Session) -> list[Job]:
    session.expire_all()
    return list(
        session.scalars(select(Job).where(Job.type == notifications.NOTIFY_RECALL).order_by(Job.id))
    )


def matches(session: Session) -> list[VehicleRecallMatch]:
    session.expire_all()
    return list(session.scalars(select(VehicleRecallMatch).order_by(VehicleRecallMatch.id)))


def drain(engine: Engine, sender: object, worker_id: str = "w1") -> int:
    """Run due jobs until none are left. Returns how many ran."""
    worker = Worker(engine, default_handlers(sender), worker_id=worker_id)  # type: ignore[arg-type]
    ran = 0
    while worker.run_once():
        ran += 1
    return ran


def requeue_all(engine: Engine) -> None:
    """Make every job runnable again, as if the queue had been replayed."""
    with engine.begin() as conn:
        conn.execute(
            update(Job).values(status="queued", run_after=Job.created_at, finished_at=None)
        )


@pytest.fixture
def civic(api: TestClient, owner: Headers) -> int:
    return add_vehicle(api, owner, nickname="Daily")


def test_ingest_queues_one_alert_per_new_match(
    engine: Engine, session: Session, civic: int
) -> None:
    tc_recalls.run(engine, TC)

    [match] = matches(session)
    [job] = alert_jobs(session)
    assert job.payload == {"match_id": match.id}
    assert job.dedupe_key == f"notify_recall:{match.id}"
    assert job.max_attempts == notifications.NOTIFY_MAX_ATTEMPTS

    tc_recalls.run(engine, TC)  # same file again: no new matches, no new jobs
    assert len(alert_jobs(session)) == 1


def test_adding_a_vehicle_sends_one_summary_of_its_recalls(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    tc_recalls.run(engine, TC)
    add_vehicle(api, owner)
    sender = FakeSender()

    drain(engine, sender)
    requeue_all(engine)
    drain(engine, sender)

    [message] = sender.sent
    assert message["Subject"] == "1 recall listed for your 2021 HONDA CIVIC"
    body = message.get_content()
    assert body.startswith("You added your 2021 HONDA CIVIC to your garage.")
    assert "Transport Canada 2023123" in body
    assert [j.payload["reason"] for j in alert_jobs(session)] == ["vehicle_added"]
    assert matches(session)[0].notified_at is not None


def test_adding_a_vehicle_without_recalls_sends_nothing(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    tc_recalls.run(engine, TC)
    add_vehicle(api, owner, year=2015)

    assert alert_jobs(session) == []


def test_summary_skips_recalls_marked_before_it_was_sent(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    tc_recalls.run(engine, TC)
    civic = add_vehicle(api, owner)
    [recall] = api.get(f"/garage/vehicles/{civic}/recalls", headers=owner).json()["recalls"]
    api.patch(
        f"/garage/vehicles/{civic}/recalls/{recall['id']}",
        json={"status": "not_applicable"},
        headers=owner,
    )
    sender = FakeSender()

    drain(engine, sender)

    assert sender.sent == []


def test_alert_job_with_an_unknown_reason_fails_without_retrying(
    engine: Engine, session: Session
) -> None:
    with engine.begin() as conn:
        queue.enqueue(conn, notifications.NOTIFY_RECALL, {"match_id": 1, "reason": "spam"})

    drain(engine, FakeSender())

    assert [j.status for j in alert_jobs(session)] == ["failed"]


def test_alert_is_emailed_to_the_owner(engine: Engine, session: Session, civic: int) -> None:
    tc_recalls.run(engine, TC)
    sender = FakeSender()

    assert drain(engine, sender) == 1

    [message] = sender.sent
    assert message["To"] == "owner@example.com"
    assert message["Subject"] == "Recall for your 2021 HONDA CIVIC (Daily): Brakes"
    body = message.get_content()
    assert "Transport Canada 2023123" in body
    assert "detail.aspx?lang=eng&rn=2023123" in body
    assert "already been repaired" in body
    assert "\n  https://www.nhtsa.gov/recalls\n" in body
    assert matches(session)[0].notified_at is not None
    assert [j.status for j in alert_jobs(session)] == ["done"]


def test_rerunning_alert_jobs_never_sends_a_duplicate_email(
    engine: Engine, session: Session, civic: int
) -> None:
    tc_recalls.run(engine, TC)
    sender = FakeSender()
    drain(engine, sender)

    for _ in range(3):
        requeue_all(engine)
        assert drain(engine, sender) == 1  # the job runs ...
    with engine.begin() as conn:  # ... and so does a second copy of it
        notifications.enqueue_recall_alerts(conn, [m.id for m in matches(session)])
    drain(engine, sender)

    assert len(sender.sent) == 1


def test_concurrent_workers_send_one_email(engine: Engine, session: Session, civic: int) -> None:
    tc_recalls.run(engine, TC)
    [match] = matches(session)
    with engine.begin() as conn:  # extra copies of the job, bypassing the dedupe key
        for _ in range(3):
            queue.enqueue(conn, notifications.NOTIFY_RECALL, {"match_id": match.id})
    sender = FakeSender(delay=0.3)

    threads = [threading.Thread(target=drain, args=(engine, sender, f"w{i}")) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(sender.sent) == 1
    assert {j.status for j in alert_jobs(session)} == {"done"}


def test_failed_send_is_retried_and_then_sent_once(
    engine: Engine, session: Session, civic: int
) -> None:
    tc_recalls.run(engine, TC)
    sender = FakeSender(fail=2)

    for _ in range(3):
        drain(engine, sender)
        requeue_due(engine)

    assert len(sender.sent) == 1
    [job] = alert_jobs(session)
    assert (job.status, job.attempts) == ("done", 3)


def test_no_email_for_a_recall_the_owner_already_handled(
    api: TestClient, owner: Headers, engine: Engine, session: Session, civic: int
) -> None:
    tc_recalls.run(engine, TC)
    [match] = matches(session)
    api.patch(
        f"/garage/vehicles/{civic}/recalls/{match.recall_id}",
        json={"status": "fixed"},
        headers=owner,
    )
    sender = FakeSender()

    assert notifications.send_recall_alert(engine, match.id, sender) == AlertOutcome.NOT_NEEDED
    drain(engine, sender)

    assert sender.sent == []
    assert [j.status for j in alert_jobs(session)] == ["done"]


def test_no_email_once_the_vehicle_is_deleted(
    api: TestClient, owner: Headers, engine: Engine, session: Session, civic: int
) -> None:
    tc_recalls.run(engine, TC)
    [match] = matches(session)
    api.delete(f"/garage/vehicles/{civic}", headers=owner)
    sender = FakeSender()

    assert notifications.send_recall_alert(engine, match.id, sender) == AlertOutcome.GONE
    drain(engine, sender)

    assert sender.sent == []


def test_alert_job_with_a_bad_payload_fails_without_retrying(
    engine: Engine, session: Session
) -> None:
    with engine.begin() as conn:
        queue.enqueue(conn, notifications.NOTIFY_RECALL, {"match_id": "seven"})

    drain(engine, FakeSender())

    [job] = alert_jobs(session)
    assert job.status == "failed"


def test_email_jobs_are_not_claimed_without_a_sender(engine: Engine, civic: int) -> None:
    tc_recalls.run(engine, TC)
    assert drain(engine, None) == 0


MAILPIT_URL = os.environ.get("MAILPIT_URL")


@pytest.mark.skipif(not MAILPIT_URL, reason="set MAILPIT_URL to test against Mailpit")
def test_alert_arrives_in_mailpit_exactly_once(
    api: TestClient, engine: Engine, session: Session
) -> None:
    email = f"owner-{uuid.uuid4().hex[:12]}@example.com"
    password = "a long test passphrase"
    api.post("/auth/register", json={"email": email, "password": password})
    token = api.post("/auth/token", data={"username": email, "password": password})
    add_vehicle(api, {"Authorization": f"Bearer {token.json()['access_token']}"})
    tc_recalls.run(engine, TC)
    sender = SmtpEmailSender(Settings(smtp_host="localhost", smtp_port=1025))

    drain(engine, sender)
    requeue_all(engine)
    drain(engine, sender)

    response = httpx.get(f"{MAILPIT_URL}/api/v1/messages", params={"limit": 200})
    response.raise_for_status()
    received = [
        m for m in response.json()["messages"] if any(to["Address"] == email for to in m["To"])
    ]
    assert len(received) == 1
    assert received[0]["Subject"].startswith("Recall for your 2021 HONDA CIVIC")


def requeue_due(engine: Engine) -> None:
    """Skip the backoff wait of queued retries."""
    with engine.begin() as conn:
        conn.execute(update(Job).where(Job.status == "queued").values(run_after=Job.created_at))
