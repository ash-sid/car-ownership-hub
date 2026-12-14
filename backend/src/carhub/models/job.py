"""Background jobs, stored in Postgres and claimed by workers."""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, SmallInteger, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from carhub.models.base import Base

JOB_STATUSES = ("queued", "running", "done", "failed")


class Job(Base):
    """A unit of background work.

    Workers claim queued jobs whose ``run_after`` has passed with
    ``SELECT ... FOR UPDATE SKIP LOCKED``, so two workers never take the same job.
    A claimed job is ``running`` until ``locked_until``; if its worker dies, the job is
    handed out again after that time.

    ``dedupe_key`` stops the same work being queued twice: at most one ``queued`` or
    ``running`` job can hold a given key.
    """

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')",
            name="status",
        ),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        # The claim query: next due job.
        Index(
            "ix_jobs_due",
            "run_after",
            "id",
            postgresql_where=text("status = 'queued'"),
        ),
        # Finding running jobs whose worker has gone away.
        Index(
            "ix_jobs_locked_until",
            "locked_until",
            postgresql_where=text("status = 'running'"),
        ),
        # Finding the latest run of a scheduled job.
        Index("ix_jobs_dedupe_key_run_after", "dedupe_key", "run_after"),
        Index(
            "uq_jobs_dedupe_key_active",
            "dedupe_key",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, server_default="5")
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    locked_by: Mapped[str | None] = mapped_column(Text)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
