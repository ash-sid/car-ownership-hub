"""Checks that keep bad upstream data and failing jobs from going unnoticed."""

from sqlalchemy import Connection, text

from carhub.pipeline.errors import IngestError

# A full dump that shrinks past this share of the last good run is treated as truncated.
# Recalls only ever grow slowly; the complaints file also loses rows to corrections.
RECALLS_MIN_RATIO = 0.9
COMPLAINTS_MIN_RATIO = 0.8

_PREVIOUS_ROWS = text(
    """
    SELECT p.rows_read - p.rows_skipped
    FROM ingestion_runs p
    JOIN ingestion_runs cur ON cur.source = p.source AND cur.id = :run_id
    WHERE p.status = 'succeeded' AND p.id <> cur.id
    ORDER BY p.id DESC
    LIMIT 1
    """
)


def check_row_count(conn: Connection, run_id: int, staged_rows: int, min_ratio: float) -> None:
    """Refuse a full load that is far smaller than the last succeeded run of the same source.

    Compares the rows staged now with the rows the previous run staged (read minus
    skipped). Raises :class:`IngestError`, which rolls the load back, so a truncated or
    broken download never replaces good data. The first run of a source has nothing to
    compare with and passes.
    """
    previous = conn.execute(_PREVIOUS_ROWS, {"run_id": run_id}).scalar()
    if previous is not None and staged_rows < min_ratio * previous:
        raise IngestError(
            f"Source has {staged_rows} rows, but the previous run had {previous} "
            f"(minimum {min_ratio:.0%}); refusing to load."
        )
