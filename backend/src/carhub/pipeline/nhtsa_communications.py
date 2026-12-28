"""NHTSA manufacturer communications ingest.

Source: the ``TSBS_RECEIVED_<from>-<to>.zip`` files that NHTSA publishes under
https://static.nhtsa.gov/odi/ffdd/tsbs/. They list the technical service bulletins,
service campaigns, warranty extensions and other communications that manufacturers send
their dealers and file with NHTSA. US government data. Each line is one communication
for one make, model and model year, so a bulletin that covers three model years
appears as three lines. Tab separated, 14 fields, no header (see ``CommRow`` for the
fields we use). The file has no title field, only a free-text summary.

One run reads every chunk (2005 to the current year), so the row-count guard compares
whole runs with each other, and a communication missing from all of the chunks is
retired. NHTSA keeps adding to the newest chunk; when a new year starts the end year of
the last chunk name moves on (see ``chunk_urls``), and the old end year's file stops
being updated.

What the loader does with the text:

* ``repair_text`` undoes the mixed encodings found in these files, and the summary is
  stored whole. Pages show an excerpt and link to NHTSA's own record.
* ``classify`` decides whether it is a free-repair program, a campaign, paperwork or an
  ordinary bulletin (see ``services/communication_kind.py``).
* Years are collapsed into ranges per communication, make and model, so a bulletin on
  2016 to 2018 is one vehicle row.
* Model years before 2000 and the placeholder year 9999 are not loaded.

Loading never queues jobs or emails: a first load would otherwise mail the whole
backlog to people who own an affected car.
"""

import csv
import logging
from collections.abc import Iterable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import TextIO

import httpx
from sqlalchemy import Connection, Engine, text

from carhub.config import get_settings
from carhub.naming import clean_name, name_key
from carhub.pipeline.communication_text import repair_text, tidy_model
from carhub.pipeline.download import download
from carhub.pipeline.errors import IngestError
from carhub.pipeline.files import open_flat_file
from carhub.pipeline.parsing import SkipCounter, blank_to_none, parse_date, parse_int
from carhub.pipeline.runs import RunStats, track_run
from carhub.pipeline.staging import copy_into_staging
from carhub.services import data_quality
from carhub.services.communication_kind import classify

__all__ = ["CommRow", "IngestError", "chunk_urls", "load_communications", "parse", "run"]

log = logging.getLogger(__name__)

RUN_SOURCE = "nhtsa_communications"
BASE_URL = "https://static.nhtsa.gov/odi/ffdd/tsbs/"
# Five-year chunks that are complete. The newest chunk, which still grows, is built from
# today's date. Checked 2026-12-28: 2000-2004 and earlier exist too but are not loaded.
FIXED_CHUNKS = ("2005-2009", "2010-2014", "2015-2019", "2020-2024")
NEWEST_CHUNK_START = 2025
STALE_AFTER = timedelta(days=60)

# Zero-based positions of the fields we use.
NHTSA_ID = 0
ADDED_ON = 2
DOCUMENT_ID = 3
COMMUNICATED_ON = 4
CAMPAIGN_ID = 5
COMM_TYPE = 6
MAKE = 7
MODEL = 8
MODEL_YEAR = 9
COMPONENTS = 10
SUMMARY = 13
FIELD_COUNT = 14

UNKNOWN_YEAR = 9999
MIN_MODEL_YEAR = 2000


@dataclass(frozen=True, slots=True)
class CommRow:
    nhtsa_id: int
    document_id: str
    campaign_id: str | None
    communicated_on: date | None
    added_on: date
    raw_type: str
    make: str
    model: str
    model_year: int
    components: str | None
    summary: str


def chunk_urls(today: date) -> list[str]:
    """Every chunk to load, oldest first. The newest ends in the current year."""
    names = [*FIXED_CHUNKS, f"{NEWEST_CHUNK_START}-{max(today.year, NEWEST_CHUNK_START)}"]
    return [f"{BASE_URL}TSBS_RECEIVED_{name}.zip" for name in names]


def parse(fh: TextIO, skipped: SkipCounter) -> Iterator[CommRow]:
    """Yield a :class:`CommRow` for each usable line."""
    reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
    for fields in reader:
        if not fields:
            continue
        if len(fields) < FIELD_COUNT:
            skipped.skip("malformed line")
            continue
        nhtsa_id = parse_int(fields[NHTSA_ID])
        added_on = parse_date(fields[ADDED_ON], "%Y%m%d")
        make = blank_to_none(fields[MAKE])
        model = blank_to_none(fields[MODEL])
        raw_type = blank_to_none(fields[COMM_TYPE])
        summary = blank_to_none("\t".join(fields[SUMMARY:]))
        if nhtsa_id is None or added_on is None or make is None or model is None or not raw_type:
            skipped.skip("missing id, date, make, model or type")
            continue
        year = parse_int(fields[MODEL_YEAR])
        if year is None or year == UNKNOWN_YEAR:
            skipped.skip("unknown model year")
            continue
        if year < MIN_MODEL_YEAR:
            skipped.skip("model year before 2000")
            continue
        if summary is None:
            skipped.skip("empty summary")
            continue
        yield CommRow(
            nhtsa_id=nhtsa_id,
            document_id=blank_to_none(fields[DOCUMENT_ID]) or "",
            campaign_id=blank_to_none(fields[CAMPAIGN_ID]),
            communicated_on=parse_date(fields[COMMUNICATED_ON], "%Y%m%d"),
            added_on=added_on,
            raw_type=raw_type,
            make=make,
            model=model,
            model_year=year,
            components=blank_to_none(fields[COMPONENTS]),
            summary=summary,
        )


_STAGING_COLUMNS = (
    "nhtsa_id",
    "document_id",
    "campaign_id",
    "communicated_on",
    "added_on",
    "raw_type",
    "kind",
    "kind_source",
    "components",
    "summary",
    "make",
    "model",
    "raw_make_key",
    "raw_model_key",
    "model_year",
)

# The communication columns, except components, are only filled on the first line of each
# communication in a run of lines: the summary can be several kilobytes, and a bulletin
# that covers many vehicles or components repeats on every one of its lines.
_CREATE_STAGING = """
CREATE TEMP TABLE stg_communications (
    nhtsa_id bigint NOT NULL,
    document_id text,
    campaign_id text,
    communicated_on date,
    added_on date,
    raw_type text,
    kind text,
    kind_source text,
    components text,
    summary text,
    make text NOT NULL,
    model text NOT NULL,
    raw_make_key text NOT NULL,
    raw_model_key text NOT NULL,
    model_year smallint NOT NULL
) ON COMMIT DROP
"""

_UPSERT = """
WITH upserted AS (
    INSERT INTO communications AS c (
        nhtsa_id, document_id, campaign_id, communicated_on, added_on, raw_type, kind,
        kind_source, components, summary
    )
    SELECT DISTINCT ON (s.nhtsa_id)
        s.nhtsa_id, s.document_id, s.campaign_id, s.communicated_on, s.added_on, s.raw_type,
        s.kind, s.kind_source, comp.components, s.summary
    FROM stg_communications s
    JOIN (
        -- A communication has one line per component; keep them all, in a stable order.
        SELECT nhtsa_id, string_agg(DISTINCT components, ' | ' ORDER BY components) AS components
        FROM stg_communications
        GROUP BY nhtsa_id
    ) comp ON comp.nhtsa_id = s.nhtsa_id
    WHERE s.summary IS NOT NULL
    ORDER BY s.nhtsa_id, s.added_on DESC, length(s.summary) DESC
    ON CONFLICT (nhtsa_id) DO UPDATE SET
        document_id = EXCLUDED.document_id,
        campaign_id = EXCLUDED.campaign_id,
        communicated_on = EXCLUDED.communicated_on,
        added_on = EXCLUDED.added_on,
        raw_type = EXCLUDED.raw_type,
        kind = EXCLUDED.kind,
        kind_source = EXCLUDED.kind_source,
        components = EXCLUDED.components,
        summary = EXCLUDED.summary,
        retired_at = NULL,
        updated_at = now()
    WHERE (
        c.document_id, c.campaign_id, c.communicated_on, c.added_on, c.raw_type, c.kind,
        c.kind_source, c.components, c.summary, c.retired_at
    ) IS DISTINCT FROM (
        EXCLUDED.document_id, EXCLUDED.campaign_id, EXCLUDED.communicated_on,
        EXCLUDED.added_on, EXCLUDED.raw_type, EXCLUDED.kind, EXCLUDED.kind_source,
        EXCLUDED.components, EXCLUDED.summary, NULL
    )
    RETURNING (c.xmax = 0) AS inserted
)
SELECT
    count(*) FILTER (WHERE inserted) AS inserted,
    count(*) FILTER (WHERE NOT inserted) AS updated
FROM upserted
"""

# Consecutive model years of one communication, make and model become one range
# (gaps-and-islands: the year minus its rank in the run stays constant inside a run).
_RANGES = """
CREATE TEMP TABLE stg_ranges ON COMMIT DROP AS
SELECT nhtsa_id, make, model, raw_make_key, raw_model_key,
       min(model_year) AS year_from, max(model_year) AS year_to
FROM (
    SELECT d.*,
           d.model_year - dense_rank() OVER (
               PARTITION BY d.nhtsa_id, d.make, d.model ORDER BY d.model_year
           ) AS island
    FROM (
        SELECT DISTINCT nhtsa_id, make, model, raw_make_key, raw_model_key, model_year
        FROM stg_communications
    ) d
) islands
GROUP BY nhtsa_id, make, model, raw_make_key, raw_model_key, island
"""
_RANGES_INDEX = "CREATE INDEX ON stg_ranges (nhtsa_id, make, model, year_from)"

# Replace only what changed, so a weekly run over unchanged data writes nothing.
_DROP_CHANGED_VEHICLES = """
DELETE FROM communication_vehicles cv
USING communications c
WHERE c.id = cv.communication_id
  AND c.nhtsa_id IN (SELECT DISTINCT nhtsa_id FROM stg_communications)
  AND NOT EXISTS (
      SELECT 1 FROM stg_ranges r
      WHERE r.nhtsa_id = c.nhtsa_id AND r.make = cv.make AND r.model = cv.model
        AND r.year_from = cv.year_from AND r.year_to = cv.year_to
  )
"""

_INSERT_VEHICLES = """
INSERT INTO communication_vehicles (
    communication_id, make, model, raw_make_key, raw_model_key, make_key, model_key,
    year_from, year_to
)
SELECT c.id, r.make, r.model, r.raw_make_key, r.raw_model_key, k.make_key, k.model_key,
       r.year_from, r.year_to
FROM stg_ranges r
JOIN communications c ON c.nhtsa_id = r.nhtsa_id
CROSS JOIN LATERAL canonical_vehicle_key(r.raw_make_key, r.raw_model_key) k
ON CONFLICT (communication_id, make, model, year_from) DO NOTHING
"""

_RETIRE = """
UPDATE communications c SET retired_at = now()
WHERE c.retired_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM stg_communications s WHERE s.nhtsa_id = c.nhtsa_id)
"""


class _Stager:
    """Turns rows into staging tuples, doing the text work once per communication."""

    def __init__(self) -> None:
        self._last_id: int | None = None

    def __call__(self, row: CommRow) -> tuple[object, ...]:
        make = clean_name(row.make)
        model = clean_name(tidy_model(row.model))
        vehicle = (make, model, name_key(make), name_key(model), row.model_year)
        if row.nhtsa_id == self._last_id:
            # Only the component differs between the lines of one communication.
            return (row.nhtsa_id, *(None,) * 7, row.components, None, *vehicle)
        self._last_id = row.nhtsa_id
        summary = repair_text(row.summary)
        result = classify(row.raw_type, summary)
        return (
            row.nhtsa_id,
            row.document_id,
            row.campaign_id,
            row.communicated_on,
            row.added_on,
            row.raw_type,
            result.kind,
            result.source,
            row.components,
            summary,
            *vehicle,
        )


def load_communications(
    conn: Connection,
    rows: Iterable[CommRow],
    stats: RunStats,
    *,
    full_load: bool = False,
) -> None:
    """Stage ``rows`` and apply them to ``communications`` in the caller's transaction.

    ``full_load`` says ``rows`` is everything NHTSA publishes, which turns on the
    row-count guard and retires communications that are no longer listed.
    """
    stats.rows_read += copy_into_staging(
        conn, _CREATE_STAGING, "stg_communications", _STAGING_COLUMNS, rows, _Stager()
    )
    if stats.rows_read == 0:
        raise IngestError("The source file contained no usable communication rows.")
    if full_load:
        data_quality.check_row_count(
            conn, stats.run_id, stats.rows_read, data_quality.COMMUNICATIONS_MIN_RATIO
        )
    inserted, updated = conn.execute(text(_UPSERT)).one()
    stats.rows_inserted += inserted
    stats.rows_updated += updated
    conn.execute(text(_RANGES))
    conn.execute(text(_RANGES_INDEX))
    conn.execute(text(_DROP_CHANGED_VEHICLES))
    conn.execute(text(_INSERT_VEHICLES))
    if full_load:
        retired = conn.execute(text(_RETIRE)).rowcount
        if retired:
            log.info("Retired %d communications missing from the source", retired)


def warn_if_stale(engine: Engine, today: date) -> None:
    """Log a warning when the newest communication NHTSA added is old.

    NHTSA moves to a new file name each year, so a loader still reading last year's
    file would quietly stop seeing anything new.
    """
    with engine.connect() as conn:
        newest = conn.execute(text("SELECT max(added_on) FROM communications")).scalar_one()
    if newest is not None and today - newest > STALE_AFTER:
        log.warning(
            "The newest manufacturer communication was added on %s, over %d days ago. "
            "NHTSA may have changed the file names (see chunk_urls).",
            newest,
            STALE_AFTER.days,
        )


def _download_chunks(folder: Path, today: date) -> list[Path]:
    """Download every chunk. If NHTSA has not yet published the new year's file name (it
    moves on at the start of a year), use the previous end year's file and say so."""
    urls = chunk_urls(today)
    paths = []
    for url in urls[:-1]:
        paths.append(download(url, folder / url.rsplit("/", 1)[1]))
    newest = urls[-1]
    try:
        paths.append(download(newest, folder / newest.rsplit("/", 1)[1]))
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 404 or today.year <= NEWEST_CHUNK_START + 1:
            raise
        fallback = chunk_urls(date(today.year - 1, 1, 1))[-1]
        log.warning("%s is not published yet; using %s", newest, fallback)
        paths.append(download(fallback, folder / fallback.rsplit("/", 1)[1]))
    return paths


def _all_rows(stack: ExitStack, paths: list[Path], skipped: SkipCounter) -> Iterator[CommRow]:
    for path in paths:
        yield from parse(open_flat_file(stack, path), skipped)


def run(engine: Engine, file: Path | None = None) -> RunStats:
    """Ingest NHTSA communications. Downloads every chunk unless ``file`` is given.

    A ``file`` is treated as a partial load: no row-count guard and nothing is retired.
    """
    today = date.today()
    with track_run(engine, RUN_SOURCE) as stats:
        if file is not None:
            paths = [file]
        else:
            paths = _download_chunks(get_settings().data_dir / "nhtsa", today)
        skipped = SkipCounter()
        with ExitStack() as stack, engine.begin() as conn:
            load_communications(
                conn, _all_rows(stack, paths, skipped), stats, full_load=file is None
            )
        stats.rows_skipped = skipped.total
        stats.rows_read += skipped.total
        if skipped.reasons:
            log.info("Skipped rows by reason: %s", skipped.reasons)
        warn_if_stale(engine, today)
    return stats
