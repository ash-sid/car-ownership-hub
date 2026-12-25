"""Recall alerts are grouped per vehicle, and a recall published by both NHTSA and
Transport Canada is emailed once."""

from datetime import date
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from carhub.models import Job, Recall, VehicleRecallMatch
from carhub.services import matching, notifications
from carhub.worker.handlers import default_handlers
from carhub.worker.runner import Worker

Headers = dict[str, str]


class Outbox:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


def publish(engine: Engine, *recalls: Recall) -> None:
    """Add recalls the way an ingest does: match them and queue alerts, in one transaction."""
    with Session(engine) as session, session.begin():
        session.add_all(recalls)
        session.flush()
        notifications.enqueue_recall_alerts(session, matching.match(session))


def recall(
    source: str, campaign: str, component: str, issued: date, mfr: str | None = None
) -> Recall:
    return Recall(
        source=source,
        campaign_number=campaign,
        make="HONDA",
        model="CR-V",
        raw_make_key="HONDA",
        raw_model_key="CRV",
        make_key="HONDA",
        model_key="CRV",
        year_from=2017,
        year_to=2017,
        component=component,
        summary=f"{source} summary for {campaign}.",
        recall_date=issued,
        manufacturer_campaign_number=mfr,
    )


def nhtsa_steering() -> Recall:
    return recall(
        "NHTSA", "18V663000", "STEERING:ELECTRIC POWER ASSIST SYSTEM", date(2018, 9, 27), "C2N, P2O"
    )


def tc_steering() -> Recall:
    return recall("TC", "2018536", "Steering", date(2018, 9, 27), "HN49")


def nhtsa_fuel() -> Recall:
    return recall("NHTSA", "17V442000", "FUEL SYSTEM, GASOLINE:DELIVERY", date(2017, 7, 13), "KH1")


def drain(engine: Engine, outbox: Outbox) -> int:
    worker = Worker(engine, default_handlers(outbox), worker_id="w1")
    ran = 0
    while worker.run_once():
        ran += 1
    return ran


@pytest.fixture
def crv(api: TestClient, owner: Headers) -> int:
    response = api.post(
        "/garage/vehicles", json={"make": "Honda", "model": "CR-V", "year": 2017}, headers=owner
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def unnotified(session: Session) -> int:
    session.expire_all()
    return len(
        session.scalars(
            select(VehicleRecallMatch).where(VehicleRecallMatch.notified_at.is_(None))
        ).all()
    )


def test_one_email_per_vehicle_with_twins_merged(
    engine: Engine, session: Session, crv: int
) -> None:
    publish(engine, nhtsa_steering(), tc_steering(), nhtsa_fuel())
    outbox = Outbox()

    assert drain(engine, outbox) == 3  # one job per match ...

    [message] = outbox.sent  # ... but one email
    assert message["Subject"] == "2 recalls for your 2017 HONDA CR-V"
    body = message.get_content()
    assert "Recall: NHTSA 18V663000 (issued 2018-09-27)" in body
    assert "Also published by Transport Canada as 2018536 (issued 2018-09-27):" in body
    assert "Recall: NHTSA 17V442000" in body
    assert "Recall: Transport Canada" not in body
    assert unnotified(session) == 0
    assert {j.status for j in session.scalars(select(Job))} == {"done"}


def test_twin_published_later_is_not_emailed_again(
    engine: Engine, session: Session, crv: int
) -> None:
    outbox = Outbox()
    publish(engine, tc_steering())
    drain(engine, outbox)

    publish(engine, nhtsa_steering())
    drain(engine, outbox)

    [message] = outbox.sent
    assert message["Subject"] == "Recall for your 2017 HONDA CR-V: Steering"
    assert unnotified(session) == 0


def test_twin_of_a_recall_the_owner_handled_is_not_emailed(
    api: TestClient, owner: Headers, engine: Engine, session: Session, crv: int
) -> None:
    publish(engine, tc_steering())
    tc_id = session.scalars(select(Recall.id).where(Recall.source == "TC")).one()
    api.patch(f"/garage/vehicles/{crv}/recalls/{tc_id}", json={"status": "fixed"}, headers=owner)
    outbox = Outbox()
    drain(engine, outbox)

    publish(engine, nhtsa_steering())
    drain(engine, outbox)

    assert outbox.sent == []


def test_new_unrelated_recall_is_still_emailed(engine: Engine, crv: int) -> None:
    outbox = Outbox()
    publish(engine, tc_steering())
    drain(engine, outbox)

    publish(engine, nhtsa_fuel())
    drain(engine, outbox)

    assert [m["Subject"] for m in outbox.sent] == [
        "Recall for your 2017 HONDA CR-V: Steering",
        "Recall for your 2017 HONDA CR-V: FUEL SYSTEM, GASOLINE:DELIVERY",
    ]


def test_garage_list_links_twins(api: TestClient, owner: Headers, engine: Engine, crv: int) -> None:
    publish(engine, nhtsa_steering(), tc_steering(), nhtsa_fuel())

    recalls = api.get(f"/garage/vehicles/{crv}/recalls", headers=owner).json()["recalls"]

    twins = {
        r["campaign_number"]: [t["campaign_number"] for t in r["also_published_as"]]
        for r in recalls
    }
    assert twins == {"18V663000": ["2018536"], "2018536": ["18V663000"], "17V442000": []}


def respelled(raw_model: str, campaign: str = "18V663000") -> Recall:
    row = recall("NHTSA", campaign, "STEERING", date(2018, 9, 27))
    row.model = raw_model  # the same campaign, listed under another spelling of the model
    return row


def test_a_campaign_listed_under_two_spellings_counts_and_emails_once(
    api: TestClient, owner: Headers, engine: Engine, crv: int
) -> None:
    publish(engine, respelled("CR-V"), respelled("CRV EX"), respelled("CR V"))

    listed = api.get(f"/garage/vehicles/{crv}/recalls", headers=owner).json()["recalls"]
    assert [r["campaign_number"] for r in listed] == ["18V663000"]
    looked_up = api.get("/vehicles/lookup", params={"make": "Honda", "model": "CRV", "year": 2017})
    assert [r["campaign_number"] for r in looked_up.json()["recalls"]] == ["18V663000"]

    outbox = Outbox()
    drain(engine, outbox)
    assert [m["Subject"] for m in outbox.sent] == ["Recall for your 2017 HONDA CR-V: STEERING"]


def test_a_respelled_model_keeps_the_owners_status_and_is_not_emailed_again(
    api: TestClient, owner: Headers, engine: Engine, session: Session, crv: int
) -> None:
    publish(engine, respelled("CR-V"))
    outbox = Outbox()
    drain(engine, outbox)
    [recall_id] = [
        r["id"] for r in api.get(f"/garage/vehicles/{crv}/recalls", headers=owner).json()["recalls"]
    ]
    api.patch(
        f"/garage/vehicles/{crv}/recalls/{recall_id}",
        json={"status": "fixed", "note": "Done in March"},
        headers=owner,
    )

    with Session(engine) as s, s.begin():  # the source corrects the spelling: old row retired
        s.execute(update(Recall).values(retired_at=func.now()))
    publish(engine, respelled("CRV"))
    drain(engine, outbox)

    [kept] = api.get(f"/garage/vehicles/{crv}/recalls", headers=owner).json()["recalls"]
    assert (kept["status"], kept["note"]) == ("fixed", "Done in March")
    assert len(outbox.sent) == 1  # only the first announcement
