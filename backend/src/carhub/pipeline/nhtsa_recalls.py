"""NHTSA recalls flat file ingest.

Source: NHTSA's Office of Defects Investigation publishes every recall campaign since
1967 as two tab-delimited files, split at 2010. Each line is one campaign applied to
one make, model, model year and recalled component. The field layout is documented
at https://static.nhtsa.gov/odi/ffdd/rcl/RCL.txt. US government data, public domain.
"""

import csv
import io
import logging
import zipfile
from collections.abc import Iterable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import TextIO

from sqlalchemy import Engine

from carhub.config import get_settings
from carhub.pipeline.download import download
from carhub.pipeline.parsing import SkipCounter, blank_to_none, parse_date, parse_int
from carhub.pipeline.recalls import IngestError, RecallRow, load_recalls
from carhub.pipeline.runs import RunStats, track_run

__all__ = ["IngestError", "RecallRow", "parse", "run"]

log = logging.getLogger(__name__)

SOURCE = "NHTSA"
RUN_SOURCE = "nhtsa_recalls"
ZIP_URLS = (
    "https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_PRE_2010.zip",
    "https://static.nhtsa.gov/odi/ffdd/rcl/FLAT_RCL_POST_2010.zip",
)

# Zero-based positions of the fields we use (see RCL.txt).
CAMPNO = 1
MAKETXT = 2
MODELTXT = 3
YEARTXT = 4
MFGCAMPNO = 5
COMPNAME = 6
RCLTYPECD = 10
POTAFF = 11
RCDATE = 15
DESC_DEFECT = 19
CONSEQUENCE_DEFECT = 20
CORRECTIVE_ACTION = 21
MIN_FIELDS = CORRECTIVE_ACTION + 1

VEHICLE_RECALL = "V"
UNKNOWN_YEAR = 9999


def parse(fh: TextIO, skipped: SkipCounter) -> Iterator[RecallRow]:
    """Yield a :class:`RecallRow` for each vehicle recall line of an RCL flat file."""
    reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
    for fields in reader:
        if not fields:
            continue
        if len(fields) < MIN_FIELDS:
            skipped.skip("malformed line")
            continue
        if fields[RCLTYPECD].strip() != VEHICLE_RECALL:
            # Equipment, tire and child-restraint campaigns.
            skipped.skip("not a vehicle recall")
            continue
        campaign = blank_to_none(fields[CAMPNO])
        make = blank_to_none(fields[MAKETXT])
        model = blank_to_none(fields[MODELTXT])
        if campaign is None or make is None or model is None:
            skipped.skip("missing campaign, make or model")
            continue
        year = parse_int(fields[YEARTXT])
        if year is None or year == UNKNOWN_YEAR or year < 1900:
            skipped.skip("unknown model year")
            continue
        yield RecallRow(
            campaign_number=campaign,
            make=make,
            model=model,
            model_year=year,
            component=blank_to_none(fields[COMPNAME]),
            summary=blank_to_none(fields[DESC_DEFECT]),
            consequence=blank_to_none(fields[CONSEQUENCE_DEFECT]),
            remedy=blank_to_none(fields[CORRECTIVE_ACTION]),
            manufacturer_campaign_number=blank_to_none(fields[MFGCAMPNO]),
            units_affected=parse_int(fields[POTAFF]),
            recall_date=parse_date(fields[RCDATE], "%Y%m%d"),
        )


def _open_flat_file(stack: ExitStack, path: Path) -> TextIO:
    """Open the single text file inside a flat-file zip (or a plain .txt file)."""
    if path.suffix.lower() != ".zip":
        return stack.enter_context(path.open(encoding="utf-8", errors="replace", newline=""))
    archive = stack.enter_context(zipfile.ZipFile(path))
    members = [name for name in archive.namelist() if name.lower().endswith(".txt")]
    if len(members) != 1:
        raise IngestError(f"Expected one .txt file in {path.name}, found {members}")
    binary = stack.enter_context(archive.open(members[0]))
    return stack.enter_context(
        io.TextIOWrapper(binary, encoding="utf-8", errors="replace", newline="")
    )


def _parse_all(handles: Iterable[TextIO], skipped: SkipCounter) -> Iterator[RecallRow]:
    for fh in handles:
        yield from parse(fh, skipped)


def run(engine: Engine, file: Path | None = None) -> RunStats:
    """Ingest the NHTSA recall flat files.

    Downloads both the pre- and post-2010 files unless ``file`` is given, in which
    case only that file (zip or extracted .txt) is loaded.
    """
    with track_run(engine, RUN_SOURCE) as stats:
        if file is not None:
            paths = [file]
        else:
            data_dir = get_settings().data_dir / "nhtsa"
            paths = [download(url, data_dir / url.rsplit("/", 1)[-1]) for url in ZIP_URLS]
        skipped = SkipCounter()
        with ExitStack() as stack, engine.begin() as conn:
            handles = [_open_flat_file(stack, path) for path in paths]
            load_recalls(conn, SOURCE, _parse_all(handles, skipped), stats)
        stats.rows_skipped = skipped.total
        stats.rows_read += skipped.total
        if skipped.reasons:
            log.info("Skipped rows by reason: %s", skipped.reasons)
    return stats
