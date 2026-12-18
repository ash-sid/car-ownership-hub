"""A full load retires rows the source no longer publishes; other loads never do."""

from collections.abc import Iterable, Iterator
from datetime import date

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Complaint, ComplaintSpike, Recall, VehicleRecallMatch
from carhub.pipeline.nhtsa_complaints import ComplaintRow, load_complaints
from carhub.pipeline.recalls import RecallRow, load_recalls
from carhub.pipeline.runs import track_run
from carhub.services import garage, matching, notifications, spikes, vehicles
from carhub.services.notifications import AlertOutcome
from carhub.services.vehicles import VehicleKey
from tests.factories import make_vehicle
from tests.fakes import FakeSender

HONDA = VehicleKey(make_key="HONDA", model_key="CIVIC")


def recall_rows(
    numbers: Iterable[int], model: str = "CIVIC", model_by_number: dict[int, str] | None = None
) -> Iterator[RecallRow]:
    for i in numbers:
        yield RecallRow(
            campaign_number=f"C{i}",
            make="HONDA",
            model=(model_by_number or {}).get(i, model),
            model_year=2020,
        )


def load(
    engine: Engine,
    rows: Iterable[RecallRow],
    *,
    source: str = "TC",
    full_load: bool = True,
) -> None:
    run_source = "tc_recalls" if source == "TC" else "nhtsa_recalls"
    with track_run(engine, run_source) as stats, engine.begin() as conn:
        load_recalls(conn, source, rows, stats, full_load=full_load)


def retired(session: Session) -> list[str]:
    session.expire_all()
    rows = session.scalars(
        select(Recall).where(Recall.retired_at.is_not(None)).order_by(Recall.campaign_number)
    )
    return [f"{r.source}:{r.campaign_number}" for r in rows]


def test_full_load_retires_recalls_missing_from_the_source(
    engine: Engine, session: Session
) -> None:
    load(engine, recall_rows(range(20)))
    load(engine, recall_rows(range(19)))
    assert retired(session) == ["TC:C19"]


def test_other_sources_are_untouched(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)), source="TC")
    load(engine, recall_rows(range(20)), source="NHTSA")
    load(engine, recall_rows(range(19)), source="TC")
    assert retired(session) == ["TC:C19"]


def test_loads_of_a_file_window_retire_nothing(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)))
    load(engine, recall_rows(range(5)), full_load=False)
    assert retired(session) == []


def test_a_row_that_reappears_is_unretired(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)))
    load(engine, recall_rows(range(19)))
    load(engine, recall_rows(range(20)))
    assert retired(session) == []


def test_a_corrected_spelling_retires_the_old_row(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)))
    load(engine, recall_rows(range(20), model_by_number={0: "CIVIK"}))

    assert retired(session) == ["TC:C0"]
    models = session.scalars(select(Recall.model).where(Recall.campaign_number == "C0"))
    assert sorted(models) == ["CIVIC", "CIVIK"]


def test_an_unchanged_rerun_writes_nothing(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)))
    stamps = dict(session.execute(select(Recall.id, Recall.updated_at)).all())

    load(engine, recall_rows(range(20)))

    session.expire_all()
    assert dict(session.execute(select(Recall.id, Recall.updated_at)).all()) == stamps
    assert retired(session) == []


def test_retired_recalls_are_hidden_from_lookup_garage_counts_and_new_matches(
    engine: Engine, session: Session
) -> None:
    load(engine, recall_rows(range(20)))
    vehicle = make_vehicle(session, make="HONDA", model="CIVIC", model_key="CIVIC", year=2020)
    matching.match(session)
    session.commit()
    load(engine, recall_rows(range(19)))
    session.expire_all()

    assert len(vehicles.recalls_for(session, HONDA, 2020)) == 19
    assert len(garage.matched_recalls(session, vehicle)) == 19
    assert matching.recall_counts(session, [vehicle.id])[vehicle.id].total == 19
    gone = session.scalars(select(Recall).where(Recall.campaign_number == "C19")).one()
    assert garage.update_match(session, vehicle, gone.id, status="fixed") is None

    newcomer = make_vehicle(
        session, email="b@example.com", make="HONDA", model="CIVIC", model_key="CIVIC", year=2020
    )
    matching.match(session)
    session.commit()
    assert len(garage.matched_recalls(session, newcomer)) == 19


def test_a_retired_recall_is_left_out_of_emails(engine: Engine, session: Session) -> None:
    load(engine, recall_rows(range(20)))
    make_vehicle(session, make="HONDA", model="CIVIC", model_key="CIVIC", year=2020)
    matching.match(session)
    session.commit()
    load(engine, recall_rows(range(19)))
    retired_match = session.scalars(
        select(VehicleRecallMatch)
        .join(Recall, Recall.id == VehicleRecallMatch.recall_id)
        .where(Recall.campaign_number == "C19")
    ).one()
    sender = FakeSender()

    outcome = notifications.send_recall_alert(engine, retired_match.id, sender)

    # The email still covers the vehicle's 19 live recalls, but not the retired one.
    assert outcome == AlertOutcome.NOT_NEEDED
    [message] = sender.sent
    assert "Transport Canada C19" not in message.get_body().get_content()  # type: ignore[union-attr]
    assert "Transport Canada C18" in message.get_body().get_content()  # type: ignore[union-attr]


def complaint_rows(numbers: Iterable[int]) -> Iterator[ComplaintRow]:
    for i in numbers:
        yield ComplaintRow(
            cmplid=f"{i}",
            odi_number=f"{i}",
            make="HONDA",
            model="CIVIC",
            model_year=2020,
            component="BRAKES",
            miles=None,
            fail_date=None,
            received_date=date(2026, 11, 10),
            crash=False,
            fire=False,
            injured=0,
            deaths=0,
            description=None,
        )


def load_complaint_rows(engine: Engine, rows: Iterable[ComplaintRow], *, full: bool = True) -> None:
    with track_run(engine, "nhtsa_complaints") as stats, engine.begin() as conn:
        load_complaints(conn, rows, stats, full_load=full)


def test_retired_complaints_leave_summaries_and_spikes(engine: Engine, session: Session) -> None:
    load_complaint_rows(engine, complaint_rows(range(10)))
    with engine.begin() as conn:
        assert len(spikes.detect_spikes(conn, date(2026, 11, 1))) == 1  # 10 vs a flat zero
    session.query(ComplaintSpike).delete()
    session.commit()

    load_complaint_rows(engine, complaint_rows(range(8)))  # 80 %: allowed, 2 retired

    assert session.scalar(select(func.count()).where(Complaint.retired_at.is_not(None))) == 2
    assert vehicles.complaint_summary(session, HONDA, 2020).total == 8
    with engine.begin() as conn:
        [spike_id] = spikes.detect_spikes(conn, date(2026, 11, 1))
    assert session.get_one(ComplaintSpike, spike_id).count == 8


def test_complaint_file_windows_retire_nothing(engine: Engine, session: Session) -> None:
    load_complaint_rows(engine, complaint_rows(range(10)))
    load_complaint_rows(engine, complaint_rows(range(3)), full=False)
    assert session.scalar(select(func.count()).where(Complaint.retired_at.is_not(None))) == 0


@pytest.mark.parametrize("flag", [True, False])
def test_reappearing_complaints_are_unretired(engine: Engine, session: Session, flag: bool) -> None:
    load_complaint_rows(engine, complaint_rows(range(10)))
    load_complaint_rows(engine, complaint_rows(range(8)))
    load_complaint_rows(engine, complaint_rows(range(10)), full=flag)
    assert session.scalar(select(func.count()).where(Complaint.retired_at.is_not(None))) == 0
