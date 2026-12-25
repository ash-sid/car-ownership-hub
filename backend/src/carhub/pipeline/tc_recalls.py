"""Transport Canada Vehicle Recalls Database (VRDB) ingest.

Source: the full monthly CSV from Transport Canada's open data portal, published
under the Open Government Licence - Canada. Each line is one recall applied to one
make, model and model year. The same line is repeated once per vehicle category
(e.g. "Bus" and "School Bus"); the loader collapses those duplicates.
"""

import csv
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

from sqlalchemy import Engine

from carhub.config import get_settings
from carhub.pipeline.download import download
from carhub.pipeline.errors import IngestError
from carhub.pipeline.parsing import SkipCounter, blank_to_none, parse_date, parse_int
from carhub.pipeline.recalls import RecallRow, load_recalls

__all__ = ["IngestError", "RecallRow", "parse", "run"]
from carhub.pipeline.runs import RunStats, track_run
from carhub.services import matching, notifications

log = logging.getLogger(__name__)

SOURCE = "TC"
RUN_SOURCE = "tc_recalls"
FULL_CSV_URL = "https://opendatatc.tc.canada.ca/vrdb_full_monthly.csv"

# Categories that aren't vehicles an owner would register in their garage.
EXCLUDED_CATEGORIES = frozenset({"Tire", "Child Car Seat", "Booster Seat", "Equipment"})

# Placeholder text Transport Canada uses for an empty field.
_NOT_ENTERED = "Not Entered"

REQUIRED_COLUMNS = frozenset(
    {
        "RECALL_NUMBER_NUM",
        "YEAR",
        "MANUFACTURER_RECALL_NO_TXT",
        "CATEGORY_ETXT",
        "MAKE_NAME_NM",
        "MODEL_NAME_NM",
        "UNIT_AFFECTED_NBR",
        "SYSTEM_TYPE_ETXT",
        "COMMENT_ETXT",
        "RECALL_DATE_DTE",
    }
)


def parse(fh: TextIO, skipped: SkipCounter) -> Iterator[RecallRow]:
    """Yield a :class:`RecallRow` for each usable line of the VRDB CSV."""
    reader = csv.DictReader(fh)
    missing = REQUIRED_COLUMNS - set(reader.fieldnames or ())
    if missing:
        raise ValueError(f"VRDB CSV is missing columns: {', '.join(sorted(missing))}")

    for line in reader:
        if line["CATEGORY_ETXT"] in EXCLUDED_CATEGORIES:
            skipped.skip("excluded category")
            continue
        campaign = parse_int(line["RECALL_NUMBER_NUM"])
        year = parse_int(line["YEAR"])
        make = blank_to_none(line["MAKE_NAME_NM"])
        model = blank_to_none(line["MODEL_NAME_NM"])
        if campaign is None or make is None or model is None:
            skipped.skip("missing campaign, make or model")
            continue
        if year is None or year < 1900:
            # Transport Canada uses -9999 for "unknown model year".
            skipped.skip("unknown model year")
            continue
        component = blank_to_none(line["SYSTEM_TYPE_ETXT"])
        yield RecallRow(
            campaign_number=str(campaign),
            make=make,
            model=model,
            model_year=year,
            component=None if component == _NOT_ENTERED else component,
            summary=blank_to_none(line["COMMENT_ETXT"]),
            manufacturer_campaign_number=blank_to_none(line["MANUFACTURER_RECALL_NO_TXT"]),
            units_affected=parse_int(line["UNIT_AFFECTED_NBR"]),
            recall_date=parse_date(line["RECALL_DATE_DTE"], "%Y-%m-%d"),
        )


def run(engine: Engine, file: Path | None = None) -> RunStats:
    """Ingest the VRDB full CSV. Downloads it unless ``file`` is given."""
    with track_run(engine, RUN_SOURCE) as stats:
        path = file or download(FULL_CSV_URL, get_settings().data_dir / "tc" / "vrdb_full.csv")
        skipped = SkipCounter()
        with path.open(encoding="utf-8-sig", newline="") as fh, engine.begin() as conn:
            load_recalls(conn, SOURCE, parse(fh, skipped), stats, full_load=file is None)
            # Same transaction: a recall is never visible without its matches, and a
            # match never exists without its alert job.
            notifications.queue_new_recall_alerts(conn, matching.match(conn))
        stats.rows_skipped = skipped.total
        stats.rows_read += skipped.total
        if skipped.reasons:
            log.info("Skipped rows by reason: %s", skipped.reasons)
    return stats
