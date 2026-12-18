"""Owner complaints filed with NHTSA (US only; Transport Canada publishes none)."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class Complaint(Base):
    """One complaint about one component of one vehicle.

    NHTSA files a complaint that names several components as several lines sharing an
    ``odi_number``; ``cmplid`` identifies each line. Mileage is stored as published
    (``miles``) and converted to kilometres (``km``), which the rest of the app uses.
    Name keys work as on :class:`carhub.models.Recall`.
    """

    __tablename__ = "complaints"
    # received_date is last so the spike check can find a model year's first
    # complaint from the index alone; lookups use the leading columns.
    __table_args__ = (
        Index(
            "ix_complaints_vehicle_lookup", "make_key", "model_key", "model_year", "received_date"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    cmplid: Mapped[str] = mapped_column(Text, unique=True)
    odi_number: Mapped[str | None] = mapped_column(Text)
    make: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    raw_make_key: Mapped[str] = mapped_column(Text)
    raw_model_key: Mapped[str] = mapped_column(Text)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    model_year: Mapped[int] = mapped_column(SmallInteger)
    component: Mapped[str | None] = mapped_column(Text)
    miles: Mapped[int | None] = mapped_column(Integer)
    km: Mapped[int | None] = mapped_column(Integer)
    fail_date: Mapped[date | None] = mapped_column(Date)
    received_date: Mapped[date | None] = mapped_column(Date, index=True)
    crash: Mapped[bool | None] = mapped_column(Boolean)
    fire: Mapped[bool | None] = mapped_column(Boolean)
    injured: Mapped[int | None] = mapped_column(SmallInteger)
    deaths: Mapped[int | None] = mapped_column(SmallInteger)
    description: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when a full load no longer contains this row; cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
