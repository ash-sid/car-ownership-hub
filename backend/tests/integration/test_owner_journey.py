"""End to end: ingest files, register, fill a garage, and let the worker send the mail.

Each test drives the system the way production does (pipelines, API, queue, worker,
email) and only fakes the two outside services: vPIC and the SMTP server.
"""

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Complaint, Job
from carhub.pipeline import nhtsa_recalls, tc_recalls
from carhub.pipeline.registry import PIPELINES
from carhub.services import reminders, spikes
from carhub.worker import queue
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Worker
from tests.factories import make_complaint
from tests.fakes import FakeSender, drain, requeue_all

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
RAV4_VIN = "2T3W1RFV5MW123456"  # the fake VIN decoder knows this one: 2021 Toyota RAV4

Headers = dict[str, str]


def subjects(sender: FakeSender) -> list[str]:
    return sorted(str(m["Subject"]) for m in sender.sent)


def test_recalls_reach_an_owner_once_however_often_everything_reruns(
    api: TestClient, owner: Headers, stranger: Headers, engine: Engine, session: Session
) -> None:
    sender = FakeSender()

    # The owner saves two cars before any recall data exists: nothing to say yet.
    rav4 = api.post("/garage/vehicles", json={"vin": RAV4_VIN}, headers=owner).json()["id"]
    civic = api.post(
        "/garage/vehicles",
        json={"make": "honda", "model": "civic", "year": 2021, "nickname": "Daily"},
        headers=owner,
    ).json()["id"]
    assert drain(engine, sender) == 0

    # Both publishers' files arrive. Matching happens inside each load.
    nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
    tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")

    garage = {v["id"]: v for v in api.get("/garage/vehicles", headers=owner).json()}
    assert garage[rav4]["recalls_needing_attention"] == 1
    assert garage[civic]["recalls_needing_attention"] == 1

    # The worker emails each car once, however often the same work is replayed.
    assert drain(engine, sender) == 2
    for _ in range(3):
        nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
        tc_recalls.run(engine, FIXTURES / "tc_recalls_sample.csv")
        requeue_all(engine)
        drain(engine, sender)
    assert subjects(sender) == [
        "Recall for your 2021 HONDA CIVIC (Daily): Brakes",
        "Recall for your 2021 TOYOTA RAV4: STEERING",
    ]
    assert {m["To"] for m in sender.sent} == {"owner@example.com"}

    # The public lookup agrees with the garage, and the recall can be marked as fixed.
    lookup = api.get(
        "/vehicles/lookup", params={"make": "Toyota", "model": "RAV4", "year": 2021}
    ).json()
    assert [r["source"] for r in lookup["recalls"]] == ["NHTSA"]
    [recall] = api.get(f"/garage/vehicles/{rav4}/recalls", headers=owner).json()["recalls"]
    done = api.patch(
        f"/garage/vehicles/{rav4}/recalls/{recall['id']}",
        json={"status": "fixed", "note": "Done at the dealer"},
        headers=owner,
    )
    assert done.status_code == 200, done.text
    after = {v["id"]: v for v in api.get("/garage/vehicles", headers=owner).json()}
    assert after[rav4]["recalls_needing_attention"] == 0
    assert after[civic]["recalls_needing_attention"] == 1

    # Another account sees none of it.
    assert api.get("/garage/vehicles", headers=stranger).json() == []
    assert api.get(f"/garage/vehicles/{rav4}/recalls", headers=stranger).status_code == 404


def test_a_car_added_after_the_data_is_loaded_gets_one_summary(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
    sender = FakeSender()

    api.post("/garage/vehicles", json={"vin": RAV4_VIN}, headers=owner)
    drain(engine, sender)
    requeue_all(engine)
    drain(engine, sender)

    assert subjects(sender) == ["1 recall listed for your 2021 TOYOTA RAV4"]


def test_a_complaint_spike_and_a_due_service_each_send_one_email(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    today = date.today()
    month = spikes.last_finished_month(today)
    session.add_all(make_complaint("ENGINE", month.replace(day=10)) for _ in range(6))
    session.commit()
    odyssey = api.post(
        "/garage/vehicles",
        json={"make": "Honda", "model": "Odyssey", "year": 2024},
        headers=owner,
    ).json()["id"]
    api.post(
        f"/garage/vehicles/{odyssey}/intervals",
        json={
            "service_type": "oil_change",
            "every_months": 6,
            "last_done_on": (today - timedelta(days=400)).isoformat(),
        },
        headers=owner,
    )
    status = api.get(f"/garage/vehicles/{odyssey}/maintenance", headers=owner).json()
    assert [i["status"] for i in status["intervals"]] == ["overdue"]

    # The scheduler queues these two checks; the worker runs them and then the emails.
    with engine.begin() as conn:
        queue.enqueue(conn, spikes.DETECT_COMPLAINT_SPIKES, dedupe_key="spikes")
        queue.enqueue(conn, reminders.CHECK_SERVICE_REMINDERS, dedupe_key="reminders")
    sender = FakeSender()
    for _ in range(3):  # the checks run first, then the emails they queued
        drain(engine, sender)
        requeue_all(engine)
    drain(engine, sender)

    assert subjects(sender) == [
        "Complaints rising for your 2024 HONDA ODYSSEY: ENGINE",
        "Service due for your 2024 HONDA ODYSSEY: Oil change",
    ]
    assert len(sender.sent) == 2
    lookup = api.get(
        "/vehicles/lookup", params={"make": "Honda", "model": "Odyssey", "year": 2024}
    ).json()
    assert [s["system"] for s in lookup["complaint_spikes"]] == ["ENGINE"]


def test_every_ingest_pipeline_is_registered_for_the_worker() -> None:
    """The worker can only run what the registry lists; the schedule uses these names."""
    assert set(PIPELINES) >= {"tc-recalls", "nhtsa-recalls", "nhtsa-complaints", "model-aliases"}
    assert {"ingest", spikes.DETECT_COMPLAINT_SPIKES} <= set(default_handlers(FakeSender()))  # type: ignore[arg-type]


def test_a_second_worker_process_finds_the_queue_empty_after_the_first(
    engine: Engine, session: Session
) -> None:
    with engine.begin() as conn:
        queue.enqueue(conn, spikes.DETECT_COMPLAINT_SPIKES, dedupe_key="spikes")
    first = Worker(engine, default_handlers(FakeSender()), worker_id="a")  # type: ignore[arg-type]
    second = Worker(engine, default_handlers(FakeSender()), worker_id="b")  # type: ignore[arg-type]

    assert first.run_once() is True
    assert second.run_once() is False
    assert session.scalar(select(func.count()).select_from(Complaint)) == 0
    assert [j.status for j in session.scalars(select(Job))] == ["done"]


def test_switching_a_kind_off_silences_it_and_back_on_catches_up(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    api.post("/garage/vehicles", json={"vin": RAV4_VIN}, headers=owner)
    api.patch("/auth/me/email-preferences", json={"email_recalls": False}, headers=owner)
    nhtsa_recalls.run(engine, FIXTURES / "nhtsa_recalls_sample.txt")
    sender = FakeSender()

    drain(engine, sender)
    assert sender.sent == []

    api.patch("/auth/me/email-preferences", json={"email_recalls": True}, headers=owner)
    for _ in range(2):
        requeue_all(engine)
        drain(engine, sender)

    assert subjects(sender) == ["Recall for your 2021 TOYOTA RAV4: STEERING"]
