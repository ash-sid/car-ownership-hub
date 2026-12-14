"""Which saved vehicles each recall applies to."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base

# What the owner says about a matched recall. New matches need attention until the
# owner says otherwise; only those are emailed about.
MATCH_STATUSES = ("needs_attention", "fixed", "not_applicable")


class VehicleRecallMatch(Base):
    """A recall that applies to a saved vehicle.

    The unique key on ``(vehicle_id, recall_id)`` makes matching idempotent: rerunning
    it can't create a second row, so an owner can't be alerted twice for one recall.
    ``notified_at`` is set when the owner has been told.

    Public data can't say whether a particular car was repaired, so the owner can mark
    a match ``fixed`` or ``not_applicable`` (with an optional note).
    """

    __tablename__ = "vehicle_recall_matches"
    __table_args__ = (
        UniqueConstraint("vehicle_id", "recall_id"),
        CheckConstraint(
            "status IN ('needs_attention', 'fixed', 'not_applicable')",
            name="status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    recall_id: Mapped[int] = mapped_column(ForeignKey("recalls.id", ondelete="CASCADE"), index=True)
    matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="needs_attention")
    status_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
