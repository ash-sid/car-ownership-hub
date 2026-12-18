"""Loading normalized recall rows into the ``recalls`` table.

Each source module parses its own file format into :class:`RecallRow` objects. This
module stages them with ``COPY`` into a temporary table, then upserts them into
``recalls`` in one statement. Sources publish full dumps, not change feeds, so the
upsert is what makes reruns safe: unchanged rows are left alone, changed rows are
updated, and only genuinely new rows are inserted.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Connection, text

from carhub.naming import clean_name, name_key
from carhub.pipeline.errors import IngestError
from carhub.pipeline.runs import RunStats
from carhub.pipeline.staging import copy_into_staging
from carhub.services import data_quality

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RecallRow:
    """One recall line from a source: a campaign applied to one make/model/year."""

    campaign_number: str
    make: str
    model: str
    model_year: int
    component: str | None = None
    summary: str | None = None
    consequence: str | None = None
    remedy: str | None = None
    manufacturer_campaign_number: str | None = None
    units_affected: int | None = None
    recall_date: date | None = None


_STAGING_COLUMNS = (
    "campaign_number",
    "make",
    "model",
    "raw_make_key",
    "raw_model_key",
    "model_year",
    "component",
    "summary",
    "consequence",
    "remedy",
    "manufacturer_campaign_number",
    "units_affected",
    "recall_date",
)

_CREATE_STAGING = """
CREATE TEMP TABLE stg_recalls (
    campaign_number text NOT NULL,
    make text NOT NULL,
    model text NOT NULL,
    raw_make_key text NOT NULL,
    raw_model_key text NOT NULL,
    model_year smallint NOT NULL,
    component text,
    summary text,
    consequence text,
    remedy text,
    manufacturer_campaign_number text,
    units_affected integer,
    recall_date date
) ON COMMIT DROP
"""

# A source can list the same campaign/make/model/year more than once (NHTSA has one
# line per recalled component; Transport Canada repeats a line per vehicle category).
# Collapse those first so each upserted row is unique. Canonical keys come from the
# canonical_vehicle_key() SQL function, which applies model_aliases.
_UPSERT = """
WITH grouped AS (
    SELECT
        campaign_number,
        make,
        model,
        min(raw_make_key) AS raw_make_key,
        min(raw_model_key) AS raw_model_key,
        model_year,
        string_agg(DISTINCT component, '; ' ORDER BY component) AS component,
        max(summary) AS summary,
        max(consequence) AS consequence,
        max(remedy) AS remedy,
        max(manufacturer_campaign_number) AS manufacturer_campaign_number,
        max(units_affected) AS units_affected,
        max(recall_date) AS recall_date
    FROM stg_recalls
    GROUP BY campaign_number, make, model, model_year
)
INSERT INTO recalls AS r (
    source, campaign_number, make, model, raw_make_key, raw_model_key, make_key, model_key,
    year_from, year_to, component, summary, consequence, remedy,
    manufacturer_campaign_number, units_affected, recall_date
)
SELECT
    :source, g.campaign_number, g.make, g.model, g.raw_make_key, g.raw_model_key,
    c.make_key, c.model_key, g.model_year, g.model_year, g.component, g.summary,
    g.consequence, g.remedy, g.manufacturer_campaign_number, g.units_affected, g.recall_date
FROM grouped g
CROSS JOIN LATERAL canonical_vehicle_key(g.raw_make_key, g.raw_model_key) c
ON CONFLICT (source, campaign_number, make, model, year_from) DO UPDATE SET
    raw_make_key = EXCLUDED.raw_make_key,
    raw_model_key = EXCLUDED.raw_model_key,
    make_key = EXCLUDED.make_key,
    model_key = EXCLUDED.model_key,
    year_to = EXCLUDED.year_to,
    component = EXCLUDED.component,
    summary = EXCLUDED.summary,
    consequence = EXCLUDED.consequence,
    remedy = EXCLUDED.remedy,
    manufacturer_campaign_number = EXCLUDED.manufacturer_campaign_number,
    units_affected = EXCLUDED.units_affected,
    recall_date = EXCLUDED.recall_date,
    retired_at = EXCLUDED.retired_at,
    updated_at = now()
WHERE (
    r.raw_make_key, r.raw_model_key, r.make_key, r.model_key, r.year_to, r.component,
    r.summary, r.consequence, r.remedy, r.manufacturer_campaign_number, r.units_affected,
    r.recall_date, r.retired_at
) IS DISTINCT FROM (
    EXCLUDED.raw_make_key, EXCLUDED.raw_model_key, EXCLUDED.make_key, EXCLUDED.model_key,
    EXCLUDED.year_to, EXCLUDED.component,
    EXCLUDED.summary, EXCLUDED.consequence, EXCLUDED.remedy,
    EXCLUDED.manufacturer_campaign_number, EXCLUDED.units_affected, EXCLUDED.recall_date,
    EXCLUDED.retired_at
)
RETURNING r.id, (r.xmax = 0) AS inserted
"""

# After a full load, a row of this source that the file no longer has is retired.
# Rows keep their id, so owners' matches stay; the upsert above clears retired_at if
# the row comes back. A spelling correction shows up as one retired row and one new one.
_RETIRE = """
UPDATE recalls r SET retired_at = now()
WHERE r.source = :source AND r.retired_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM stg_recalls s
      WHERE s.campaign_number = r.campaign_number AND s.make = r.make
        AND s.model = r.model AND s.model_year = r.year_from
  )
"""


def load_recalls(
    conn: Connection,
    source: str,
    rows: Iterable[RecallRow],
    stats: RunStats,
    *,
    full_load: bool = False,
) -> None:
    """Stage ``rows`` and upsert them into ``recalls`` for ``source``.

    Runs inside the caller's transaction: if anything fails, nothing is written.
    ``full_load`` says ``rows`` is the whole published file (not a hand-picked window),
    which turns on the row-count guard.
    Updates ``stats`` with rows read, inserted and updated, and the new recall ids.
    """
    stats.rows_read += copy_into_staging(
        conn, _CREATE_STAGING, "stg_recalls", _STAGING_COLUMNS, rows, _staging_tuple
    )

    if stats.rows_read == 0:
        raise IngestError("The source file contained no usable recall rows.")
    if full_load:
        data_quality.check_row_count(
            conn, stats.run_id, stats.rows_read, data_quality.RECALLS_MIN_RATIO
        )

    for recall_id, inserted in conn.execute(text(_UPSERT), {"source": source}):
        if inserted:
            stats.rows_inserted += 1
            stats.new_ids.append(recall_id)
        else:
            stats.rows_updated += 1

    if full_load:
        retired = conn.execute(text(_RETIRE), {"source": source}).rowcount
        if retired:
            log.info("Retired %d %s recalls missing from the source", retired, source)


def _staging_tuple(row: RecallRow) -> tuple[object, ...]:
    make = clean_name(row.make)
    model = clean_name(row.model)
    return (
        row.campaign_number,
        make,
        model,
        name_key(make),
        name_key(model),
        row.model_year,
        row.component,
        row.summary,
        row.consequence,
        row.remedy,
        row.manufacturer_campaign_number,
        row.units_affected,
        row.recall_date,
    )
