"""Problems found by the data-quality check that the operator has been told about."""

from datetime import datetime

from sqlalchemy import DateTime, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class DataQualityAlert(Base):
    """A problem that currently holds, such as a stale ingest or a failed job.

    ``(kind, subject)`` is unique so the same problem is reported once. The row is
    deleted when the problem goes away, so a relapse reports again.
    """

    __tablename__ = "data_quality_alerts"
    __table_args__ = (UniqueConstraint("kind", "subject"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
