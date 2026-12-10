"""Which saved vehicles each recall applies to."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class VehicleRecallMatch(Base):
    """A recall that applies to a saved vehicle.

    The unique key on ``(vehicle_id, recall_id)`` makes matching idempotent: rerunning
    it can't create a second row, so an owner can't be alerted twice for one recall.
    ``notified_at`` is set when the owner has been told.
    """

    __tablename__ = "vehicle_recall_matches"
    __table_args__ = (UniqueConstraint("vehicle_id", "recall_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    recall_id: Mapped[int] = mapped_column(ForeignKey("recalls.id", ondelete="CASCADE"), index=True)
    matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
