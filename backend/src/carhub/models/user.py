"""User accounts."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Text, func, true
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class User(Base):
    """An account. ``email`` is stored lower-cased so lookups are case-insensitive."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Email preferences. ``emails_enabled`` is a master switch over the three kinds.
    emails_enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    email_recalls: Mapped[bool] = mapped_column(Boolean, server_default=true())
    email_reminders: Mapped[bool] = mapped_column(Boolean, server_default=true())
    email_spikes: Mapped[bool] = mapped_column(Boolean, server_default=true())
