"""Sudden rises in complaints, and which saved vehicles were alerted about them."""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class ComplaintSpike(Base):
    """A month in which complaints about one system of one model year rose well above
    the 12 months before it.

    ``system`` is the top-level component (the text before the first ``:``).
    ``limited_history`` marks a model year whose complaints began less than six months
    before ``period``: its baseline is short, so part of the rise may just be more cars
    on the road.
    """

    __tablename__ = "complaint_spikes"
    __table_args__ = (
        UniqueConstraint("make_key", "model_key", "model_year", "system", "period"),
        Index("ix_complaint_spikes_vehicle", "make_key", "model_key", "model_year", "period"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    model_year: Mapped[int] = mapped_column(SmallInteger)
    system: Mapped[str] = mapped_column(Text)
    period: Mapped[date] = mapped_column(Date)
    count: Mapped[int] = mapped_column(Integer)
    baseline_mean: Mapped[float] = mapped_column(Float)
    baseline_std: Mapped[float] = mapped_column(Float)
    limited_history: Mapped[bool] = mapped_column(Boolean)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class VehicleSpikeAlert(Base):
    """A spike that applies to a saved vehicle. The unique key means an owner is
    alerted at most once per spike; ``notified_at`` is set when they have been."""

    __tablename__ = "vehicle_spike_alerts"
    __table_args__ = (UniqueConstraint("vehicle_id", "spike_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    spike_id: Mapped[int] = mapped_column(
        ForeignKey("complaint_spikes.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
