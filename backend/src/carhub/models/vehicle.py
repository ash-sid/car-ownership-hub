"""Vehicles users save to their garage, and their odometer history."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from carhub.models.base import Base


class Vehicle(Base):
    """A vehicle in a user's garage.

    Name keys work as on :class:`carhub.models.Recall`, so the same alias rules apply
    to what users type and to what the sources publish.
    """

    __tablename__ = "vehicles"
    __table_args__ = (
        Index(
            "uq_vehicles_user_id_vin",
            "user_id",
            "vin",
            unique=True,
            postgresql_where=text("vin IS NOT NULL"),
        ),
        Index("ix_vehicles_lookup", "make_key", "model_key", "model_year"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    vin: Mapped[str | None] = mapped_column(Text)
    make: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    raw_make_key: Mapped[str] = mapped_column(Text)
    raw_model_key: Mapped[str] = mapped_column(Text)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    model_year: Mapped[int] = mapped_column(SmallInteger)
    nickname: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    odometer_readings: Mapped[list["OdometerReading"]] = relationship(
        back_populates="vehicle",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="OdometerReading.read_on",
    )


class OdometerReading(Base):
    """The odometer value (in km) on a given day."""

    __tablename__ = "odometer_readings"
    __table_args__ = (
        CheckConstraint("km >= 0", name="km_non_negative"),
        Index("ix_odometer_readings_vehicle_id_read_on", "vehicle_id", "read_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    km: Mapped[int] = mapped_column(Integer)
    read_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    vehicle: Mapped[Vehicle] = relationship(back_populates="odometer_readings")
