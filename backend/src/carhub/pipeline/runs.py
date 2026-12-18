"""Recording each pipeline run in ``ingestion_runs``."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import Engine, func, insert, update

from carhub.cache import get_cache
from carhub.models import IngestionRun

log = logging.getLogger(__name__)

_MAX_ERROR_LENGTH = 4000


@dataclass
class RunStats:
    """Counters a pipeline fills in while it runs."""

    run_id: int
    rows_read: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    rows_skipped: int = 0
    new_ids: list[int] = field(default_factory=list)


@contextmanager
def track_run(engine: Engine, source: str) -> Iterator[RunStats]:
    """Create a ``running`` ingestion_runs row, then mark it succeeded or failed.

    The run row is written in its own transactions, separate from the data load,
    so a failed load still leaves a ``failed`` record behind.
    """
    with engine.begin() as conn:
        run_id = conn.execute(
            insert(IngestionRun).values(source=source, status="running").returning(IngestionRun.id)
        ).scalar_one()

    stats = RunStats(run_id=run_id)
    try:
        yield stats
    except BaseException as exc:
        _finish(engine, stats, status="failed", error=f"{type(exc).__name__}: {exc}")
        log.exception("Ingest run %d (%s) failed", run_id, source)
        raise
    _finish(engine, stats, status="succeeded", error=None)
    # Cached lookups may now be out of date. Bumping after the commit means a request
    # can't re-cache the old data under the new version.
    get_cache().bump_version()
    log.info(
        "Ingest run %d (%s) succeeded: read=%d inserted=%d updated=%d skipped=%d",
        run_id,
        source,
        stats.rows_read,
        stats.rows_inserted,
        stats.rows_updated,
        stats.rows_skipped,
    )


def _finish(engine: Engine, stats: RunStats, *, status: str, error: str | None) -> None:
    with engine.begin() as conn:
        conn.execute(
            update(IngestionRun)
            .where(IngestionRun.id == stats.run_id)
            .values(
                status=status,
                finished_at=func.now(),
                rows_read=stats.rows_read,
                rows_inserted=stats.rows_inserted,
                rows_updated=stats.rows_updated,
                rows_skipped=stats.rows_skipped,
                error=error[:_MAX_ERROR_LENGTH] if error else None,
            )
        )
