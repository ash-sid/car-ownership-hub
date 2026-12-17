"""Spike alerts: one email per spike per saved vehicle, only for the latest month."""

from datetime import date

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import ComplaintSpike, Job, Vehicle, VehicleSpikeAlert
from carhub.pipeline import registry
from carhub.services import spikes
from carhub.services.notifications import AlertOutcome
from carhub.worker.handlers import run_ingest
from carhub.worker.queue import ClaimedJob
from carhub.worker.runner import JobContext
from tests.factories import make_complaint, make_vehicle
from tests.fakes import FakeSender, drain, requeue_all

TODAY = date(2026, 12, 16)
NOV, OCT, SEP = date(2026, 11, 1), date(2026, 10, 1), date(2026, 9, 1)


def complaints(session: Session, month: date, n: int = 5, system: str = "ENGINE") -> None:
    session.add_all(make_complaint(system, month.replace(day=10)) for _ in range(n))
    session.commit()


def odyssey(session: Session, email: str = "owner@example.com", year: int = 2024) -> int:
    return make_vehicle(session, email=email, model="ODYSSEY", model_key="ODYSSEY", year=year).id


def check(engine: Engine) -> tuple[list[int], list[int]]:
    return spikes.run_spike_check(engine, TODAY)


def count(session: Session, model: type) -> int:
    session.expire_all()
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_owner_gets_one_email_per_spike_across_reruns(engine: Engine, session: Session) -> None:
    odyssey(session)
    odyssey(session, year=2025)  # other model year: not affected
    complaints(session, NOV)
    sender = FakeSender()

    spike_ids, alert_ids = check(engine)
    assert (len(spike_ids), len(alert_ids)) == (1, 1)
    assert check(engine) == ([], [])
    drain(engine, sender)
    requeue_all(engine)
    drain(engine, sender)

    [message] = sender.sent
    assert message["Subject"] == "Complaints rising for your 2024 HONDA ODYSSEY: ENGINE"
    session.expire_all()
    assert session.scalars(select(VehicleSpikeAlert.notified_at)).one() is not None


def test_first_run_alerts_only_latest_month(engine: Engine, session: Session) -> None:
    odyssey(session)
    complaints(session, SEP, system="STEERING")
    complaints(session, NOV)

    check(engine)

    session.expire_all()
    assert [s.period for s in session.scalars(select(ComplaintSpike))] == [NOV]
    assert count(session, VehicleSpikeAlert) == 1


def test_continuing_spike_not_emailed_again(engine: Engine, session: Session) -> None:
    car = odyssey(session)
    october = ComplaintSpike(
        make_key="HONDA",
        model_key="ODYSSEY",
        model_year=2024,
        system="ENGINE",
        period=OCT,
        count=5,
        baseline_mean=0.0,
        baseline_std=0.0,
        limited_history=False,
    )
    session.add(october)
    session.flush()
    session.add(VehicleSpikeAlert(vehicle_id=car, spike_id=october.id))
    session.commit()
    complaints(session, NOV, n=20)

    spike_ids, alert_ids = check(engine)

    assert len(spike_ids) == 1
    assert alert_ids == []


def test_backfill_stores_without_alerts(engine: Engine, session: Session) -> None:
    odyssey(session)
    complaints(session, SEP)

    assert spikes.backfill_spikes(engine, TODAY, months=3) == 1

    session.expire_all()
    assert [s.period for s in session.scalars(select(ComplaintSpike))] == [SEP]
    assert count(session, VehicleSpikeAlert) == 0
    assert count(session, Job) == 0


def test_deleted_vehicle_alert_is_gone(engine: Engine, session: Session) -> None:
    car = odyssey(session)
    complaints(session, NOV)
    _, [alert_id] = check(engine)
    session.delete(session.get_one(Vehicle, car))
    session.commit()

    assert spikes.send_spike_alert(engine, alert_id, FakeSender()) is AlertOutcome.GONE


def test_two_systems_one_email(engine: Engine, session: Session) -> None:
    odyssey(session)
    complaints(session, NOV)
    complaints(session, NOV, system="STEERING")
    _, (first, second) = check(engine)
    sender = FakeSender()

    assert spikes.send_spike_alert(engine, first, sender) is AlertOutcome.SENT
    assert spikes.send_spike_alert(engine, second, sender) is AlertOutcome.ALREADY_SENT
    [message] = sender.sent
    assert message["Subject"] == "Complaints rising for your 2024 HONDA ODYSSEY"
    body = message.get_content()
    assert "ENGINE: 5 complaints in November 2026" in body
    assert "STEERING: 5 complaints in November 2026" in body


def test_spike_email_text(engine: Engine, session: Session) -> None:
    odyssey(session)
    complaints(session, NOV)  # no earlier complaints: limited history
    _, [alert_id] = check(engine)
    sender = FakeSender()

    spikes.send_spike_alert(engine, alert_id, sender)

    body = sender.sent[0].get_content()
    assert "a usual 0.0 a month" in body
    assert "This is a rise in reports, not a confirmed defect." in body
    assert spikes.LIMITED_HISTORY_NOTE in body
    assert "https://www.nhtsa.gov/recalls" in body


def test_complaints_ingest_queues_spike_check(
    engine: Engine, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(registry.PIPELINES, "nhtsa-complaints", lambda _engine, _path: None)
    job = ClaimedJob(1, "ingest", {"pipeline": "nhtsa-complaints"}, 1, 3, "w1")

    run_ingest(JobContext(engine, job))

    session.expire_all()
    [queued] = session.scalars(select(Job)).all()
    assert queued.type == spikes.DETECT_COMPLAINT_SPIKES


def test_backfill_command(
    engine: Engine, session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    complaints(session, SEP)
    from carhub.worker.__main__ import main

    assert main(["backfill-spikes", "--months", "24"]) == 0

    assert "stored 1 spikes" in capsys.readouterr().out
    assert count(session, ComplaintSpike) == 1


def test_spike_running_three_months_emails_once(engine: Engine, session: Session) -> None:
    odyssey(session)
    sender = FakeSender()
    for month, today, n in (
        (OCT, date(2026, 11, 16), 5),
        (NOV, TODAY, 20),
        (date(2026, 12, 1), date(2027, 1, 16), 60),
    ):
        complaints(session, month, n=n)
        spike_ids, _ = spikes.run_spike_check(engine, today)
        assert len(spike_ids) == 1
        drain(engine, sender)

    assert len(sender.sent) == 1
    assert count(session, VehicleSpikeAlert) == 3  # continuing months stored, not emailed


def test_backfilled_spike_still_alerts_when_it_continues(engine: Engine, session: Session) -> None:
    odyssey(session)
    complaints(session, OCT)
    spikes.backfill_spikes(engine, TODAY, months=1)  # October, no alerts
    complaints(session, NOV, n=20)

    _, alert_ids = check(engine)

    assert len(alert_ids) == 1
