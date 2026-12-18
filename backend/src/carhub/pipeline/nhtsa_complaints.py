"""NHTSA owner complaints flat file ingest.

Source: ``FLAT_CMPL.zip`` from NHTSA's Office of Defects Investigation, every
safety complaint received since 1995 (about 2.3 million lines, 1.6 GB unzipped).
Layout: https://static.nhtsa.gov/odi/ffdd/cmpl/CMPL.txt. US government data, public
domain. The same data is also published in five-year ``COMPLAINTS_RECEIVED_*.zip``
chunks, which can be passed with ``--file`` to load a smaller window.

The layout has drifted over time, and the parser allows for it:

* Fields 21-49 were added between 2007 and 2015, and fields 50-51 in April 2026.
  Only fields 1-20 are required; product type (field 46) is used when present.
* Since a May 2021 system update, blank Y/N fields are published as ``N`` and
  blank numbers as ``0``. A mileage of 0 is treated as unknown, not as a new car.
* Personal details (city, partial VIN, dealer, vehicle operator) are not loaded.
"""

import csv
import logging
from collections.abc import Iterable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TextIO

from sqlalchemy import Connection, Engine, text

from carhub.config import get_settings
from carhub.naming import clean_name, name_key
from carhub.pipeline.download import download
from carhub.pipeline.errors import IngestError
from carhub.pipeline.files import open_flat_file
from carhub.pipeline.parsing import SkipCounter, blank_to_none, parse_date, parse_int
from carhub.pipeline.runs import RunStats, track_run
from carhub.pipeline.staging import copy_into_staging
from carhub.services import data_quality

__all__ = ["ComplaintRow", "IngestError", "miles_to_km", "parse", "run"]

log = logging.getLogger(__name__)

RUN_SOURCE = "nhtsa_complaints"
ZIP_URL = "https://static.nhtsa.gov/odi/ffdd/cmpl/FLAT_CMPL.zip"

# Zero-based positions of the fields we use (see CMPL.txt).
CMPLID = 0
ODINO = 1
MAKETXT = 3
MODELTXT = 4
YEARTXT = 5
CRASH = 6
FAILDATE = 7
FIRE = 8
INJURED = 9
DEATHS = 10
COMPDESC = 11
LDATE = 16
MILES = 17
CDESCR = 19
PROD_TYPE = 45
MIN_FIELDS = CDESCR + 1

KM_PER_MILE = 1.609344
UNKNOWN_YEAR = 9999
# Odometer readings above this are data-entry errors (the file has values like 9999999).
MAX_PLAUSIBLE_MILES = 1_000_000
NON_VEHICLE_PRODUCT_TYPES = frozenset({"T", "E", "C"})  # tires, equipment, child seats


@dataclass(frozen=True, slots=True)
class ComplaintRow:
    cmplid: str
    odi_number: str | None
    make: str
    model: str
    model_year: int
    component: str | None
    miles: int | None
    fail_date: date | None
    received_date: date | None
    crash: bool | None
    fire: bool | None
    injured: int | None
    deaths: int | None
    description: str | None

    @property
    def km(self) -> int | None:
        return miles_to_km(self.miles)


def miles_to_km(miles: int | None) -> int | None:
    """Convert a mileage to whole kilometres."""
    return None if miles is None else round(miles * KM_PER_MILE)


def _yes_no(value: str) -> bool | None:
    flag = value.strip().upper()
    if flag == "Y":
        return True
    if flag == "N":
        return False
    return None


def _mileage(value: str) -> int | None:
    miles = parse_int(value)
    if miles is None or miles <= 0 or miles > MAX_PLAUSIBLE_MILES:
        return None
    return miles


def parse(fh: TextIO, skipped: SkipCounter) -> Iterator[ComplaintRow]:
    """Yield a :class:`ComplaintRow` for each vehicle complaint line."""
    reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
    for fields in reader:
        if not fields:
            continue
        if len(fields) < MIN_FIELDS:
            skipped.skip("malformed line")
            continue
        if len(fields) > PROD_TYPE and fields[PROD_TYPE].strip() in NON_VEHICLE_PRODUCT_TYPES:
            skipped.skip("not a vehicle complaint")
            continue
        cmplid = blank_to_none(fields[CMPLID])
        make = blank_to_none(fields[MAKETXT])
        model = blank_to_none(fields[MODELTXT])
        if cmplid is None or make is None or model is None:
            skipped.skip("missing id, make or model")
            continue
        year = parse_int(fields[YEARTXT])
        if year is None or year == UNKNOWN_YEAR or year < 1900:
            skipped.skip("unknown model year")
            continue
        yield ComplaintRow(
            cmplid=cmplid,
            odi_number=blank_to_none(fields[ODINO]),
            make=make,
            model=model,
            model_year=year,
            component=blank_to_none(fields[COMPDESC]),
            miles=_mileage(fields[MILES]),
            fail_date=parse_date(fields[FAILDATE], "%Y%m%d"),
            received_date=parse_date(fields[LDATE], "%Y%m%d"),
            crash=_yes_no(fields[CRASH]),
            fire=_yes_no(fields[FIRE]),
            injured=parse_int(fields[INJURED]),
            deaths=parse_int(fields[DEATHS]),
            description=blank_to_none(fields[CDESCR]),
        )


_STAGING_COLUMNS = (
    "cmplid",
    "odi_number",
    "make",
    "model",
    "raw_make_key",
    "raw_model_key",
    "model_year",
    "component",
    "miles",
    "km",
    "fail_date",
    "received_date",
    "crash",
    "fire",
    "injured",
    "deaths",
    "description",
)

_CREATE_STAGING = """
CREATE TEMP TABLE stg_complaints (
    cmplid text NOT NULL,
    odi_number text,
    make text NOT NULL,
    model text NOT NULL,
    raw_make_key text NOT NULL,
    raw_model_key text NOT NULL,
    model_year smallint NOT NULL,
    component text,
    miles integer,
    km integer,
    fail_date date,
    received_date date,
    crash boolean,
    fire boolean,
    injured smallint,
    deaths smallint,
    description text
) ON COMMIT DROP
"""

# Counted in SQL rather than returned row by row: a full load touches millions of rows.
_UPSERT = """
WITH upserted AS (
    INSERT INTO complaints AS c (
        cmplid, odi_number, make, model, raw_make_key, raw_model_key, make_key, model_key,
        model_year, component, miles, km, fail_date, received_date, crash, fire,
        injured, deaths, description
    )
    SELECT DISTINCT ON (s.cmplid)
        s.cmplid, s.odi_number, s.make, s.model, s.raw_make_key, s.raw_model_key,
        k.make_key, k.model_key, s.model_year, s.component, s.miles, s.km, s.fail_date,
        s.received_date, s.crash, s.fire, s.injured, s.deaths, s.description
    FROM stg_complaints s
    CROSS JOIN LATERAL canonical_vehicle_key(s.raw_make_key, s.raw_model_key) k
    ORDER BY s.cmplid
    ON CONFLICT (cmplid) DO UPDATE SET
        odi_number = EXCLUDED.odi_number,
        make = EXCLUDED.make,
        model = EXCLUDED.model,
        raw_make_key = EXCLUDED.raw_make_key,
        raw_model_key = EXCLUDED.raw_model_key,
        make_key = EXCLUDED.make_key,
        model_key = EXCLUDED.model_key,
        model_year = EXCLUDED.model_year,
        component = EXCLUDED.component,
        miles = EXCLUDED.miles,
        km = EXCLUDED.km,
        fail_date = EXCLUDED.fail_date,
        received_date = EXCLUDED.received_date,
        crash = EXCLUDED.crash,
        fire = EXCLUDED.fire,
        injured = EXCLUDED.injured,
        deaths = EXCLUDED.deaths,
        description = EXCLUDED.description,
        retired_at = EXCLUDED.retired_at,
        updated_at = now()
    WHERE (
        c.odi_number, c.make, c.model, c.raw_make_key, c.raw_model_key, c.make_key,
        c.model_key, c.model_year, c.component, c.miles, c.km, c.fail_date,
        c.received_date, c.crash, c.fire, c.injured, c.deaths, c.description, c.retired_at
    ) IS DISTINCT FROM (
        EXCLUDED.odi_number, EXCLUDED.make, EXCLUDED.model, EXCLUDED.raw_make_key,
        EXCLUDED.raw_model_key, EXCLUDED.make_key, EXCLUDED.model_key, EXCLUDED.model_year,
        EXCLUDED.component, EXCLUDED.miles, EXCLUDED.km, EXCLUDED.fail_date,
        EXCLUDED.received_date, EXCLUDED.crash, EXCLUDED.fire, EXCLUDED.injured,
        EXCLUDED.deaths, EXCLUDED.description, EXCLUDED.retired_at
    )
    RETURNING (c.xmax = 0) AS inserted
)
SELECT
    count(*) FILTER (WHERE inserted) AS inserted,
    count(*) FILTER (WHERE NOT inserted) AS updated
FROM upserted
"""

# After a full load, complaints missing from the file are retired (and un-retired by the
# upsert if they return). An anti-join against staging, so unchanged rows aren't written.
_RETIRE = """
UPDATE complaints c SET retired_at = now()
WHERE c.retired_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM stg_complaints s WHERE s.cmplid = c.cmplid)
"""


def _staging_tuple(row: ComplaintRow) -> tuple[object, ...]:
    make = clean_name(row.make)
    model = clean_name(row.model)
    return (
        row.cmplid,
        row.odi_number,
        make,
        model,
        name_key(make),
        name_key(model),
        row.model_year,
        row.component,
        row.miles,
        row.km,
        row.fail_date,
        row.received_date,
        row.crash,
        row.fire,
        row.injured,
        row.deaths,
        row.description,
    )


def load_complaints(
    conn: Connection,
    rows: Iterable[ComplaintRow],
    stats: RunStats,
    *,
    full_load: bool = False,
) -> None:
    """Stage ``rows`` and upsert them into ``complaints`` in the caller's transaction.

    ``full_load`` says ``rows`` is the whole published file, which turns on the
    row-count guard.
    """
    stats.rows_read += copy_into_staging(
        conn, _CREATE_STAGING, "stg_complaints", _STAGING_COLUMNS, rows, _staging_tuple
    )
    if stats.rows_read == 0:
        raise IngestError("The source file contained no usable complaint rows.")
    if full_load:
        data_quality.check_row_count(
            conn, stats.run_id, stats.rows_read, data_quality.COMPLAINTS_MIN_RATIO
        )
    inserted, updated = conn.execute(text(_UPSERT)).one()
    stats.rows_inserted += inserted
    stats.rows_updated += updated
    if full_load:
        retired = conn.execute(text(_RETIRE)).rowcount
        if retired:
            log.info("Retired %d complaints missing from the source", retired)


def run(engine: Engine, file: Path | None = None) -> RunStats:
    """Ingest NHTSA complaints. Downloads ``FLAT_CMPL.zip`` unless ``file`` is given."""
    with track_run(engine, RUN_SOURCE) as stats:
        path = file or download(ZIP_URL, get_settings().data_dir / "nhtsa" / "FLAT_CMPL.zip")
        skipped = SkipCounter()
        with ExitStack() as stack, engine.begin() as conn:
            load_complaints(
                conn, parse(open_flat_file(stack, path), skipped), stats, full_load=file is None
            )
        stats.rows_skipped = skipped.total
        stats.rows_read += skipped.total
        if skipped.reasons:
            log.info("Skipped rows by reason: %s", skipped.reasons)
    return stats
