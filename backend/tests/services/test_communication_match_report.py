from datetime import date

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from carhub.models import Communication, CommunicationVehicle, Recall
from carhub.services.communication_match_report import MakeRate, match_rates


def _vehicle(session: Session, nhtsa_id: int, make: str, model: str) -> None:
    comm = Communication(
        nhtsa_id=nhtsa_id,
        document_id="D",
        added_on=date(2025, 1, 1),
        raw_type="Other",
        kind="bulletin",
        kind_source="type",
        summary="s",
    )
    session.add(comm)
    session.flush()
    session.add(
        CommunicationVehicle(
            communication_id=comm.id,
            make=make,
            model=model,
            raw_make_key=make,
            raw_model_key=model,
            make_key=make,
            model_key=model,
            year_from=2017,
            year_to=2017,
        )
    )


def test_match_rates_count_models_that_recalls_or_complaints_also_use(
    engine: Engine, session: Session
) -> None:
    _vehicle(session, 1, "HONDA", "CIVIC")  # matches the recall below
    _vehicle(session, 2, "HONDA", "CIVICX")  # no counterpart
    _vehicle(session, 3, "HONDA", "CIVIC")
    _vehicle(session, 4, "FORD", "F150")
    session.add(
        Recall(
            source="NHTSA",
            campaign_number="1",
            make="HONDA",
            model="CIVIC",
            raw_make_key="HONDA",
            raw_model_key="CIVIC",
            make_key="HONDA",
            model_key="CIVIC",
            year_from=2017,
            year_to=2017,
        )
    )
    session.commit()

    with engine.connect() as conn:
        rates = match_rates(conn)

    assert rates == [MakeRate("HONDA", 3, 2), MakeRate("FORD", 1, 0)]
    assert rates[0].share == 2 / 3


def test_match_rates_limit_to_the_busiest_makes(engine: Engine, session: Session) -> None:
    for i, make in enumerate(["A", "B", "C"]):
        _vehicle(session, i, make, "M")
    session.commit()

    with engine.connect() as conn:
        assert len(match_rates(conn, top_n=2)) == 2
