from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from carhub.models import IngestionRun, Recall
from carhub.pipeline import tc_recalls
from carhub.pipeline.parsing import SkipCounter

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "tc_recalls_sample.csv"


def _parse(path: Path) -> tuple[list[tc_recalls.RecallRow], SkipCounter]:
    skipped = SkipCounter()
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(tc_recalls.parse(fh, skipped))
    return rows, skipped


def test_parse_maps_fields_and_skips_unusable_rows() -> None:
    rows, skipped = _parse(FIXTURE)

    assert len(rows) == 5
    assert skipped.reasons == {"unknown model year": 1, "excluded category": 1}

    civic = rows[0]
    assert civic.campaign_number == "2023123"
    assert (civic.make, civic.model, civic.model_year) == ("HONDA", "CIVIC", 2020)
    assert civic.component == "Brakes"
    assert civic.summary == "On certain vehicles, the brake master cylinder\nmay leak."
    assert civic.manufacturer_campaign_number == "23V-456"
    assert civic.units_affected == 1500
    assert civic.recall_date == date(2023, 3, 14)

    bus = rows[2]
    assert bus.component is None  # "Not Entered"
    assert bus.manufacturer_campaign_number is None


def test_parse_rejects_csv_without_expected_columns(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("A,B\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        _parse(bad)


def test_run_loads_recalls_and_records_the_run(engine: Engine, session: Session) -> None:
    stats = tc_recalls.run(engine, FIXTURE)

    # 7 lines: 1 unknown year, 1 tire skipped; the two Blue Bird lines collapse into one.
    assert (stats.rows_read, stats.rows_skipped) == (7, 2)
    assert (stats.rows_inserted, stats.rows_updated) == (4, 0)
    assert len(stats.new_ids) == 4

    recalls = session.scalars(select(Recall).order_by(Recall.campaign_number, Recall.year_from))
    summary = [(r.campaign_number, r.make, r.model, r.year_from, r.year_to) for r in recalls]
    assert summary == [
        ("2023123", "HONDA", "CIVIC", 2020, 2020),
        ("2023123", "HONDA", "CIVIC", 2021, 2021),
        ("2024001", "BLUE BIRD", "VISION", 2019, 2019),
        ("2024004", "MERCEDES-BENZ", "GLE 350", 2022, 2022),
    ]
    benz = session.scalars(select(Recall).where(Recall.campaign_number == "2024004")).one()
    assert (benz.source, benz.make_key, benz.model_key) == ("TC", "MERCEDESBENZ", "GLE350")

    run = session.get(IngestionRun, stats.run_id)
    assert run is not None
    assert run.source == "tc_recalls"
    assert run.status == "succeeded"
    assert run.finished_at is not None
    assert (run.rows_read, run.rows_inserted, run.rows_updated, run.rows_skipped) == (7, 4, 0, 2)


def test_rerunning_the_same_file_changes_nothing(engine: Engine) -> None:
    tc_recalls.run(engine, FIXTURE)
    again = tc_recalls.run(engine, FIXTURE)
    assert (again.rows_inserted, again.rows_updated, again.new_ids) == (0, 0, [])


def test_changed_rows_are_updated_in_place(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    tc_recalls.run(engine, FIXTURE)
    changed = tmp_path / "changed.csv"
    changed.write_bytes(
        FIXTURE.read_bytes().replace(b"Wiring harness may chafe.", b"Revised."),
    )

    stats = tc_recalls.run(engine, changed)

    assert (stats.rows_inserted, stats.rows_updated) == (0, 1)
    benz = session.scalars(select(Recall).where(Recall.campaign_number == "2024004")).one()
    assert benz.summary == "Revised."
    assert benz.updated_at > benz.first_seen_at


def test_failed_run_is_recorded_and_writes_nothing(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    only_header = tmp_path / "empty.csv"
    only_header.write_bytes(FIXTURE.read_bytes().splitlines(keepends=True)[0])

    with pytest.raises(tc_recalls.IngestError):
        tc_recalls.run(engine, only_header)

    run = session.scalars(select(IngestionRun)).one()
    assert run.status == "failed"
    assert run.error is not None
    assert "no usable recall rows" in run.error
    assert session.scalars(select(Recall)).first() is None
