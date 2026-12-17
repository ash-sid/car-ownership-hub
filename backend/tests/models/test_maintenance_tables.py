"""Database rules on service logs and intervals."""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from carhub.models import MaintenanceLog, ServiceInterval, User, Vehicle


@pytest.fixture
def vehicle(session: Session) -> Vehicle:
    user = User(email="owner@example.com", password_hash="x")
    session.add(user)
    session.flush()
    car = Vehicle(
        user_id=user.id,
        make="HONDA",
        model="CR-V",
        raw_make_key="HONDA",
        raw_model_key="CRV",
        make_key="HONDA",
        model_key="CRV",
        model_year=2017,
    )
    session.add(car)
    session.commit()
    return car


def _interval(vehicle: Vehicle, **kwargs: object) -> ServiceInterval:
    values: dict[str, object] = {
        "vehicle_id": vehicle.id,
        "service_type": "oil_change",
        "label": None,
        "label_key": "",
        "every_km": 8000,
        "every_months": 12,
    }
    values.update(kwargs)
    return ServiceInterval(**values)


def _rejected(session: Session, row: object) -> None:
    session.add(row)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_interval_needs_a_limit(session: Session, vehicle: Vehicle) -> None:
    _rejected(session, _interval(vehicle, every_km=None, every_months=None))


def test_interval_limits_must_be_positive(session: Session, vehicle: Vehicle) -> None:
    _rejected(session, _interval(vehicle, every_km=0))


def test_label_only_for_other(session: Session, vehicle: Vehicle) -> None:
    _rejected(session, _interval(vehicle, label="Oil", label_key="OIL"))
    _rejected(session, _interval(vehicle, service_type="other"))


def test_unknown_service_type_rejected(session: Session, vehicle: Vehicle) -> None:
    _rejected(session, _interval(vehicle, service_type="detailing"))
    _rejected(
        session,
        MaintenanceLog(
            vehicle_id=vehicle.id,
            service_type="detailing",
            label_key="",
            serviced_on=date(2026, 12, 1),
        ),
    )


def test_one_interval_per_type_and_label(session: Session, vehicle: Vehicle) -> None:
    other = {"service_type": "other", "label": "Timing belt", "label_key": "TIMINGBELT"}
    session.add(_interval(vehicle, **other))
    session.add(_interval(vehicle, service_type="other", label="Valves", label_key="VALVES"))
    session.commit()
    _rejected(session, _interval(vehicle, **{**other, "label": "timing  belt"}))


def test_logs_deleted_with_vehicle(session: Session, vehicle: Vehicle) -> None:
    session.add(
        MaintenanceLog(
            vehicle_id=vehicle.id,
            service_type="oil_change",
            label_key="",
            serviced_on=date(2026, 12, 1),
            km=12000,
        )
    )
    session.add(_interval(vehicle))
    session.commit()
    session.delete(vehicle)
    session.commit()
    assert session.scalars(select(MaintenanceLog)).all() == []
    assert session.scalars(select(ServiceInterval)).all() == []
