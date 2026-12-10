"""Mapping of source make/model spellings to one canonical vehicle name."""

from sqlalchemy import CheckConstraint, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base


class ModelAlias(Base):
    """Maps a make (``model_key`` null) or a make + model to a canonical name.

    Keys are :func:`carhub.naming.name_key` forms. Make-only aliases are applied first,
    so model aliases are keyed by the canonical make (an alias for "C 300" is filed
    under MERCEDESBENZ, and also catches a record spelled "M-B" / "C300").
    The resolution itself lives in the ``canonical_vehicle_key`` SQL function.
    """

    __tablename__ = "model_aliases"
    __table_args__ = (
        UniqueConstraint("make_key", "model_key", postgresql_nulls_not_distinct=True),
        CheckConstraint(
            "(model_key IS NULL) = (canonical_model IS NULL)"
            " AND (canonical_model IS NULL) = (canonical_model_key IS NULL)",
            name="make_only_or_model",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    make_key: Mapped[str] = mapped_column(Text)
    model_key: Mapped[str | None] = mapped_column(Text)
    canonical_make: Mapped[str] = mapped_column(Text)
    canonical_model: Mapped[str | None] = mapped_column(Text)
    canonical_make_key: Mapped[str] = mapped_column(Text)
    canonical_model_key: Mapped[str | None] = mapped_column(Text)
