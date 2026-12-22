"""Email preferences: four switches per user, checked when an email would be sent."""

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from carhub.models import ServiceReminder, VehicleRecallMatch
from carhub.pipeline import tc_recalls
from carhub.services import reminders, spikes
from carhub.worker import queue
from tests.api.test_recall_alerts import add_vehicle
from tests.factories import make_complaint
from tests.fakes import FakeSender, drain, requeue_all

TC = Path(__file__).resolve().parent.parent / "fixtures" / "tc_recalls_sample.csv"
URL = "/auth/me/email-preferences"
Headers = dict[str, str]


def set_prefs(api: TestClient, headers: Headers, **changes: bool) -> dict[str, bool]:
    response = api.patch(URL, json=changes, headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_defaults_are_all_on(api: TestClient, owner: Headers) -> None:
    assert api.get(URL, headers=owner).json() == {
        "emails_enabled": True,
        "email_recalls": True,
        "email_reminders": True,
        "email_spikes": True,
    }


def test_patch_changes_only_the_fields_sent(api: TestClient, owner: Headers) -> None:
    set_prefs(api, owner, email_spikes=False)

    assert api.get(URL, headers=owner).json() == {
        "emails_enabled": True,
        "email_recalls": True,
        "email_reminders": True,
        "email_spikes": False,
    }


def test_requires_a_token(api: TestClient) -> None:
    assert api.get(URL).status_code == 401
    assert api.patch(URL, json={"email_recalls": False}).status_code == 401


def test_users_have_separate_settings(api: TestClient, owner: Headers, stranger: Headers) -> None:
    set_prefs(api, owner, email_recalls=False)

    assert api.get(URL, headers=stranger).json()["email_recalls"] is True


def test_recalls_off_sends_nothing_and_leaves_matches_unnotified(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    add_vehicle(api, owner)
    set_prefs(api, owner, email_recalls=False)
    tc_recalls.run(engine, TC)
    sender = FakeSender()

    drain(engine, sender)

    assert sender.sent == []
    session.expire_all()
    assert session.scalars(select(VehicleRecallMatch.notified_at)).one() is None


def test_turning_recalls_back_on_lists_the_missed_recall_once(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    add_vehicle(api, owner)
    set_prefs(api, owner, email_recalls=False)
    tc_recalls.run(engine, TC)
    sender = FakeSender()
    drain(engine, sender)

    set_prefs(api, owner, email_recalls=True)
    requeue_all(engine)
    drain(engine, sender)
    requeue_all(engine)
    drain(engine, sender)

    [message] = sender.sent
    assert "Transport Canada 2023123" in message.get_content()


def test_master_switch_overrides_the_kind_switch(
    api: TestClient, owner: Headers, engine: Engine
) -> None:
    add_vehicle(api, owner)
    set_prefs(api, owner, emails_enabled=False, email_recalls=True)
    tc_recalls.run(engine, TC)
    sender = FakeSender()

    drain(engine, sender)

    assert sender.sent == []


def test_reminders_off_sends_nothing(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    car = add_vehicle(api, owner)
    api.post(
        f"/garage/vehicles/{car}/intervals",
        json={
            "service_type": "oil_change",
            "every_months": 6,
            "last_done_on": (date.today() - timedelta(days=400)).isoformat(),
        },
        headers=owner,
    )
    set_prefs(api, owner, email_reminders=False)
    with engine.begin() as conn:
        queue.enqueue(conn, reminders.CHECK_SERVICE_REMINDERS, dedupe_key="reminders")
    sender = FakeSender()

    drain(engine, sender)
    drain(engine, sender)

    assert sender.sent == []
    session.expire_all()
    assert session.scalars(select(ServiceReminder.notified_at)).one() is not None


def test_spikes_off_sends_nothing(
    api: TestClient, owner: Headers, engine: Engine, session: Session
) -> None:
    month = spikes.last_finished_month(date.today())
    session.add_all(
        make_complaint("ENGINE", month.replace(day=10), model_key="CIVIC", year=2021)
        for _ in range(6)
    )
    session.commit()
    add_vehicle(api, owner)
    set_prefs(api, owner, email_spikes=False)
    spikes.run_spike_check(engine, date.today())
    sender = FakeSender()

    drain(engine, sender)

    assert sender.sent == []
