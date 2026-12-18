"""Safety recalls from NHTSA and Transport Canada."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base

RECALL_SOURCES = ("NHTSA", "TC")


class Recall(Base):
    """A recall campaign as it applies to one make, model and model-year range.

    ``make`` and ``model`` keep the source's spelling (tidied up) for display.
    ``raw_make_key`` and ``raw_model_key`` are those names reduced to letters and
    digits. ``make_key`` and ``model_key`` are the canonical keys after applying
    ``model_aliases``; they are what vehicles are matched on.

    Free-text fields from the sources are ``text`` rather than length-limited,
    because the published field sizes aren't always respected.
    """

    __tablename__ = "recalls"
    __table_args__ = (
        UniqueConstraint("source", "campaign_number", "make", "model", "year_from"),
        CheckConstraint("source IN ('NHTSA', 'TC')", name="source"),
        CheckConstraint("year_to >= year_from", name="year_range"),
        Index("ix_recalls_vehicle_lookup", "make_key", "model_key", "year_from", "year_to"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(8))
    campaign_number: Mapped[str] = mapped_column(String(32))
    make: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    raw_make_key: Mapped[str] = mapped_column(Text)
    raw_model_key: Mapped[str] = mapped_column(Text)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    year_from: Mapped[int] = mapped_column(SmallInteger)
    year_to: Mapped[int] = mapped_column(SmallInteger)
    component: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    consequence: Mapped[str | None] = mapped_column(Text)
    remedy: Mapped[str | None] = mapped_column(Text)
    manufacturer_campaign_number: Mapped[str | None] = mapped_column(Text)
    units_affected: Mapped[int | None] = mapped_column(Integer)
    recall_date: Mapped[date | None] = mapped_column(Date)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when a full load no longer contains this row; cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
