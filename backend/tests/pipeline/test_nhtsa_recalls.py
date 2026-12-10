import zipfile
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from carhub.models import Recall
from carhub.pipeline import nhtsa_recalls
from carhub.pipeline.parsing import SkipCounter

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "nhtsa_recalls_sample.txt"


def _parse(path: Path) -> tuple[list[nhtsa_recalls.RecallRow], SkipCounter]:
    skipped = SkipCounter()
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(nhtsa_recalls.parse(fh, skipped))
    return rows, skipped


def test_parse_maps_fields_and_skips_non_vehicle_and_unknown_year() -> None:
    rows, skipped = _parse(FIXTURE)

    assert len(rows) == 4
    assert skipped.reasons == {"not a vehicle recall": 1, "unknown model year": 1}

    rav4 = rows[0]
    assert rav4.campaign_number == "23V123000"
    assert (rav4.make, rav4.model, rav4.model_year) == ("TOYOTA", "RAV4", 2021)
    assert rav4.component == "STEERING"
    assert (rav4.summary, rav4.consequence, rav4.remedy) == (
        "Defect.",
        "Crash risk.",
        "Dealers will repair.",
    )
    assert rav4.manufacturer_campaign_number == "23TA05"
    assert rav4.units_affected == 1000
    assert rav4.recall_date == date(2023, 3, 1)

    f150 = rows[3]
    assert f150.units_affected is None
    assert f150.recall_date is None  # "00000000"
    assert f150.consequence is None


def test_parse_skips_short_lines(tmp_path: Path) -> None:
    short = tmp_path / "short.txt"
    short.write_bytes(b"1\t23V1\tFORD\r\n")
    rows, skipped = _parse(short)
    assert rows == []
    assert skipped.reasons == {"malformed line": 1}


def test_run_merges_component_lines_into_one_recall(engine: Engine, session: Session) -> None:
    stats = nhtsa_recalls.run(engine, FIXTURE)

    assert (stats.rows_read, stats.rows_skipped) == (6, 2)
    assert (stats.rows_inserted, stats.rows_updated) == (3, 0)

    rav4_2021 = session.scalars(
        select(Recall).where(Recall.campaign_number == "23V123000", Recall.year_from == 2021)
    ).one()
    assert rav4_2021.source == "NHTSA"
    assert rav4_2021.component == "STEERING; SUSPENSION:FRONT"


def test_run_reads_zipped_flat_file_and_is_idempotent(engine: Engine, tmp_path: Path) -> None:
    archive = tmp_path / "FLAT_RCL_TEST.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(FIXTURE, "FLAT_RCL_TEST.txt")

    first = nhtsa_recalls.run(engine, archive)
    second = nhtsa_recalls.run(engine, archive)

    assert first.rows_inserted == 3
    assert (second.rows_inserted, second.rows_updated) == (0, 0)


def test_zip_with_unexpected_contents_fails(engine: Engine, tmp_path: Path) -> None:
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("a.txt", "")
        zf.writestr("b.txt", "")

    with pytest.raises(nhtsa_recalls.IngestError, match=r"Expected one \.txt file"):
        nhtsa_recalls.run(engine, archive)
