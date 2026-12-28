"""Manufacturer communications that NHTSA publishes: bulletins, campaigns, extensions."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base

COMMUNICATION_KINDS = ("extension", "campaign", "bulletin", "admin")
KIND_SOURCES = ("type", "text")


class Communication(Base):
    """One communication a manufacturer filed with NHTSA, stored once.

    ``raw_type`` is NHTSA's own communication type, kept as published. ``kind`` is what
    we conclude it is (see ``services/communication_kind.py``), and ``kind_source`` says
    whether that came from the type or only from the wording of the text. NHTSA types
    some real warranty extensions as plain service bulletins, so the text matters.
    ``summary`` is the full cleaned text; pages show a short excerpt and link to NHTSA.
    """

    __tablename__ = "communications"
    __table_args__ = (
        CheckConstraint("kind IN ('extension', 'campaign', 'bulletin', 'admin')", name="kind"),
        CheckConstraint("kind_source IN ('type', 'text')", name="kind_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nhtsa_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    document_id: Mapped[str] = mapped_column(Text)
    campaign_id: Mapped[str | None] = mapped_column(Text)
    communicated_on: Mapped[date | None] = mapped_column(Date)
    added_on: Mapped[date] = mapped_column(Date)
    raw_type: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    kind_source: Mapped[str] = mapped_column(Text)
    components: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when a full load no longer contains this row; cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommunicationVehicle(Base):
    """A make, model and run of model years that a communication covers.

    Names and keys work as on ``Recall``: ``make`` and ``model`` are the tidied source
    spelling, the ``raw_*_key`` columns reduce them to letters and digits, and
    ``make_key`` and ``model_key`` apply ``model_aliases``.
    """

    __tablename__ = "communication_vehicles"
    __table_args__ = (
        UniqueConstraint("communication_id", "make", "model", "year_from"),
        CheckConstraint("year_to >= year_from", name="year_range"),
        Index("ix_communication_vehicles_lookup", "make_key", "model_key", "year_from", "year_to"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    communication_id: Mapped[int] = mapped_column(
        ForeignKey("communications.id", ondelete="CASCADE")
    )
    make: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    raw_make_key: Mapped[str] = mapped_column(Text)
    raw_model_key: Mapped[str] = mapped_column(Text)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str] = mapped_column(Text)
    year_from: Mapped[int] = mapped_column(SmallInteger)
    year_to: Mapped[int] = mapped_column(SmallInteger)
