"""Rows for tests that work below the API."""

import itertools
from datetime import date

from sqlalchemy.orm import Session

from carhub.models import Complaint, User, Vehicle

_complaint_ids = itertools.count(1)


def make_vehicle(
    session: Session,
    *,
    email: str = "owner@example.com",
    make: str = "HONDA",
    model: str = "CR-V",
    model_key: str = "CRV",
    year: int = 2017,
) -> Vehicle:
    """A user (created if new) with one vehicle, committed."""
    user = session.query(User).filter_by(email=email).one_or_none()
    if user is None:
        user = User(email=email, password_hash="x")
        session.add(user)
        session.flush()
    vehicle = Vehicle(
        user_id=user.id,
        make=make,
        model=model,
        raw_make_key=make,
        raw_model_key=model_key,
        make_key=make,
        model_key=model_key,
        model_year=year,
    )
    session.add(vehicle)
    session.commit()
    return vehicle


def make_complaint(
    system: str,
    received: date,
    *,
    odi: str | None = None,
    model_key: str = "ODYSSEY",
    year: int = 2024,
) -> Complaint:
    """An unsaved HONDA complaint about ``system`` received on ``received``."""
    n = next(_complaint_ids)
    return Complaint(
        cmplid=f"C{n}",
        odi_number=odi or f"ODI{n}",
        make="HONDA",
        model=model_key,
        raw_make_key="HONDA",
        raw_model_key=model_key,
        make_key="HONDA",
        model_key=model_key,
        model_year=year,
        component=system,
        received_date=received,
    )
