"""Rows for tests that work below the API."""

from sqlalchemy.orm import Session

from carhub.models import User, Vehicle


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
