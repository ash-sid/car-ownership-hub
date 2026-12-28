"""Loading the curated make/model alias list and re-keying existing rows.

The alias list is a CSV checked into the repository
(``carhub/pipeline/data/model_aliases.csv``) with columns
``make, model, canonical_make, canonical_model``. A blank ``model`` and
``canonical_model`` make a make-only alias (``CHEVY`` -> ``CHEVROLET``).

Loading replaces the whole table, then recomputes the canonical keys of every
already-loaded row so new aliases apply retroactively, and matches any recalls that
now line up with saved vehicles (queueing alerts for them). Existing matches are kept
even if a re-key means they would no longer match: owners may already have been told
about them.
"""

import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from sqlalchemy import Connection, Engine, delete, insert, text

from carhub.models import ModelAlias
from carhub.naming import clean_name, name_key
from carhub.pipeline.runs import RunStats, track_run
from carhub.services import matching, notifications

log = logging.getLogger(__name__)

RUN_SOURCE = "model_aliases"
DEFAULT_FILE = Path(__file__).resolve().parent / "data" / "model_aliases.csv"
COLUMNS = ("make", "model", "canonical_make", "canonical_model")

# Tables with raw_make_key/raw_model_key -> make_key/model_key columns.
KEYED_TABLES = ("recalls", "complaints", "vehicles", "communication_vehicles")

_REFRESH = """
UPDATE {table} t
SET make_key = c.make_key, model_key = c.model_key
FROM (
    SELECT x.id, k.make_key, k.model_key
    FROM {table} x
    CROSS JOIN LATERAL canonical_vehicle_key(x.raw_make_key, x.raw_model_key) k
) c
WHERE t.id = c.id
  AND (t.make_key, t.model_key) IS DISTINCT FROM (c.make_key, c.model_key)
"""


@dataclass(frozen=True, slots=True)
class AliasRow:
    make_key: str
    model_key: str | None
    canonical_make: str
    canonical_model: str | None

    @property
    def canonical_make_key(self) -> str:
        return name_key(self.canonical_make)

    @property
    def canonical_model_key(self) -> str | None:
        return name_key(self.canonical_model) if self.canonical_model else None


def parse(fh: TextIO) -> list[AliasRow]:
    """Parse and validate the alias CSV.

    Rows that reduce to the same key are merged; conflicting targets are an error.
    Rows whose target equals their own key are dropped as no-ops.
    """
    reader = csv.DictReader(fh)
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError(f"Alias CSV must have columns {', '.join(COLUMNS)}")

    by_key: dict[tuple[str, str | None], AliasRow] = {}
    for line_no, line in enumerate(reader, start=2):
        make = clean_name(line["make"] or "")
        model = clean_name(line["model"] or "") or None
        canonical_make = clean_name(line["canonical_make"] or "")
        canonical_model = clean_name(line["canonical_model"] or "") or None
        if not make or not canonical_make:
            raise ValueError(f"Line {line_no}: make and canonical_make are required")
        if (model is None) != (canonical_model is None):
            raise ValueError(
                f"Line {line_no}: model and canonical_model must both be set or both blank"
            )
        row = AliasRow(
            make_key=name_key(make),
            model_key=name_key(model) if model else None,
            canonical_make=canonical_make,
            canonical_model=canonical_model,
        )
        if (row.make_key, row.model_key) == (row.canonical_make_key, row.canonical_model_key):
            continue
        key = (row.make_key, row.model_key)
        existing = by_key.get(key)
        if existing is not None and (
            existing.canonical_make_key,
            existing.canonical_model_key,
        ) != (row.canonical_make_key, row.canonical_model_key):
            raise ValueError(f"Line {line_no}: conflicting aliases for {make} {model or ''}")
        by_key[key] = row
    return list(by_key.values())


def refresh_canonical_keys(conn: Connection) -> int:
    """Recompute canonical keys on every keyed table. Returns rows changed."""
    changed = 0
    for table in KEYED_TABLES:
        result = conn.execute(text(_REFRESH.format(table=table)))
        log.info("Re-keyed %d rows in %s", result.rowcount, table)
        changed += result.rowcount
    return changed


def run(engine: Engine, file: Path | None = None) -> RunStats:
    """Replace the alias table from the CSV and re-key existing rows."""
    with track_run(engine, RUN_SOURCE) as stats:
        with (file or DEFAULT_FILE).open(encoding="utf-8", newline="") as fh:
            aliases = parse(fh)
        stats.rows_read = len(aliases)
        with engine.begin() as conn:
            conn.execute(delete(ModelAlias))
            if aliases:
                conn.execute(
                    insert(ModelAlias),
                    [
                        {
                            "make_key": a.make_key,
                            "model_key": a.model_key,
                            "canonical_make": a.canonical_make,
                            "canonical_model": a.canonical_model,
                            "canonical_make_key": a.canonical_make_key,
                            "canonical_model_key": a.canonical_model_key,
                        }
                        for a in aliases
                    ],
                )
            stats.rows_inserted = len(aliases)
            stats.rows_updated = refresh_canonical_keys(conn)
            # Re-keyed rows can line up with vehicles they didn't match before.
            notifications.queue_new_recall_alerts(conn, matching.match(conn))
    return stats
