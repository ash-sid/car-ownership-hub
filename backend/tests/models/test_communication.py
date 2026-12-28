"""Database rules on manufacturer communications and the vehicles they list."""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from carhub.models import Communication, CommunicationVehicle, ModelAlias
from carhub.pipeline import aliases


def _communication(**kwargs: object) -> Communication:
    values: dict[str, object] = {
        "nhtsa_id": 11014069,
        "document_id": "P4A05, P4A06",
        "added_on": date(2025, 2, 10),
        "raw_type": "Service Bulletin/Repair Instructions",
        "kind": "extension",
        "kind_source": "text",
        "summary": "INFINITI is conducting a warranty extension.",
    }
    values.update(kwargs)
    return Communication(**values)


def _vehicle(communication_id: int, **kwargs: object) -> CommunicationVehicle:
    values: dict[str, object] = {
        "communication_id": communication_id,
        "make": "INFINITI",
        "model": "Q50",
        "raw_make_key": "INFINITI",
        "raw_model_key": "Q50",
        "make_key": "INFINITI",
        "model_key": "Q50",
        "year_from": 2016,
        "year_to": 2018,
    }
    values.update(kwargs)
    return CommunicationVehicle(**values)


def test_deleting_a_communication_deletes_its_vehicles(session: Session) -> None:
    comm = _communication()
    session.add(comm)
    session.flush()
    session.add_all([_vehicle(comm.id), _vehicle(comm.id, model="Q60", year_from=2017)])
    session.commit()

    session.delete(comm)
    session.commit()

    assert session.scalars(select(CommunicationVehicle)).all() == []


@pytest.mark.parametrize(("field", "value"), [("kind", "other"), ("kind_source", "guess")])
def test_kind_columns_only_accept_known_values(session: Session, field: str, value: str) -> None:
    session.add(_communication(**{field: value}))

    with pytest.raises(IntegrityError):
        session.commit()


def test_year_range_must_not_run_backwards(session: Session) -> None:
    comm = _communication()
    session.add(comm)
    session.flush()
    session.add(_vehicle(comm.id, year_from=2018, year_to=2016))

    with pytest.raises(IntegrityError):
        session.commit()


def test_nhtsa_id_is_unique(session: Session) -> None:
    session.add_all([_communication(), _communication()])

    with pytest.raises(IntegrityError):
        session.commit()


def test_new_aliases_rekey_communication_vehicles(session: Session) -> None:
    comm = _communication()
    session.add(comm)
    session.flush()
    session.add(_vehicle(comm.id, model="Q50 S", raw_model_key="Q50S", model_key="Q50S"))
    session.add(
        ModelAlias(
            make_key="INFINITI",
            model_key="Q50S",
            canonical_make="INFINITI",
            canonical_model="Q50",
            canonical_make_key="INFINITI",
            canonical_model_key="Q50",
        )
    )
    session.commit()

    with session.get_bind().begin() as conn:
        aliases.refresh_canonical_keys(conn)
    session.expire_all()

    vehicle = session.scalars(select(CommunicationVehicle)).one()
    assert (vehicle.make_key, vehicle.model_key) == ("INFINITI", "Q50")
    assert vehicle.raw_model_key == "Q50S"
