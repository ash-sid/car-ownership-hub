"""The manufacturer-communications loader, run on real lines from NHTSA's files."""

import logging
from datetime import date
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from carhub.models import Communication, CommunicationVehicle, IngestionRun, Job
from carhub.pipeline import aliases, nhtsa_communications
from carhub.pipeline.errors import IngestError
from carhub.pipeline.nhtsa_communications import CommRow, load_communications
from carhub.pipeline.parsing import SkipCounter
from carhub.pipeline.runs import track_run

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "nhtsa_communications_sample.txt"
Q50_ID = 11014069


def _parse(path: Path = FIXTURE) -> tuple[list[CommRow], SkipCounter]:
    skipped = SkipCounter()
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(nhtsa_communications.parse(fh, skipped))
    return rows, skipped


def _vehicles(session: Session, nhtsa_id: int) -> list[tuple[str, int, int]]:
    session.expire_all()
    found = session.execute(
        select(
            CommunicationVehicle.model, CommunicationVehicle.year_from, CommunicationVehicle.year_to
        )
        .join(Communication)
        .where(Communication.nhtsa_id == nhtsa_id)
        .order_by(CommunicationVehicle.model, CommunicationVehicle.year_from)
    )
    return [tuple(r) for r in found]  # type: ignore[misc]


def _counts(session: Session) -> tuple[int, int]:
    session.expire_all()
    return (
        session.scalar(select(func.count()).select_from(Communication)) or 0,
        session.scalar(select(func.count()).select_from(CommunicationVehicle)) or 0,
    )


def test_parse_maps_fields() -> None:
    rows, _ = _parse()

    q50 = rows[0]
    assert q50.nhtsa_id == Q50_ID
    assert q50.added_on == date(2025, 2, 10)
    assert q50.document_id == "P4A05, P4A06"
    assert q50.communicated_on == date(2025, 2, 4)
    assert q50.campaign_id is None
    assert q50.raw_type == "Service Bulletin/Repair Instructions"
    assert (q50.make, q50.model, q50.model_year) == ("INFINITI", "Q50", 2016)
    assert q50.components == "ENGINE"
    assert q50.summary.startswith("***** Retailer Announcement *****")

    campaign = next(r for r in rows if r.raw_type == "Service Campaign")
    assert campaign.campaign_id == "N242436180"


def test_parse_skips_malformed_unknown_year_and_pre_2000_and_counts_reasons() -> None:
    rows, skipped = _parse()

    assert len(rows) == 15
    assert skipped.reasons == {
        "malformed line": 1,
        "unknown model year": 1,
        "model year before 2000": 1,
    }
    assert {r.model_year for r in rows}.isdisjoint({9999, 1998})


def test_chunk_urls_builds_the_current_end_year_from_today() -> None:
    assert nhtsa_communications.chunk_urls(date(2026, 12, 28))[-1].endswith(
        "TSBS_RECEIVED_2025-2026.zip"
    )
    assert nhtsa_communications.chunk_urls(date(2027, 1, 5))[-1].endswith(
        "TSBS_RECEIVED_2025-2027.zip"
    )


def test_chunk_urls_lists_older_fixed_chunks_first() -> None:
    urls = nhtsa_communications.chunk_urls(date(2026, 12, 28))

    assert [u.rsplit("_", 1)[1] for u in urls] == [
        "2005-2009.zip",
        "2010-2014.zip",
        "2015-2019.zip",
        "2020-2024.zip",
        "2025-2026.zip",
    ]
    assert all(u.startswith("https://static.nhtsa.gov/odi/ffdd/tsbs/") for u in urls)


def test_run_loads_communications_and_collapses_years_into_ranges(
    engine: Engine, session: Session
) -> None:
    stats = nhtsa_communications.run(engine, FIXTURE)

    assert (stats.rows_inserted, stats.rows_updated, stats.rows_skipped) == (8, 0, 3)
    assert _counts(session) == (8, 10)
    assert _vehicles(session, Q50_ID) == [("Q50", 2016, 2018), ("Q60", 2017, 2018)]
    # 2010 and 2011 are one range; 2013 follows a gap and is its own row.
    assert _vehicles(session, 10065567) == [("XJ", 2010, 2011), ("XJ", 2013, 2013)]


def test_run_classifies_and_stores_cleaned_summary(engine: Engine, session: Session) -> None:
    nhtsa_communications.run(engine, FIXTURE)

    q50 = session.scalars(select(Communication).where(Communication.nhtsa_id == Q50_ID)).one()
    assert (q50.kind, q50.kind_source) == ("extension", "text")
    assert "turbocharger" in q50.summary
    assert "warranty extension" in q50.summary
    assert q50.added_on == date(2025, 2, 10)

    kinds = {c.nhtsa_id: (c.kind, c.kind_source) for c in session.scalars(select(Communication))}
    assert kinds[11007076] == ("admin", "type")  # warranty newsletter
    assert kinds[11004886] == ("campaign", "type")
    assert kinds[10086288] == ("bulletin", "type")


def test_run_repairs_garbled_text_and_tidies_model_names(engine: Engine, session: Session) -> None:
    nhtsa_communications.run(engine, FIXTURE)

    accord = session.scalars(select(Communication).where(Communication.nhtsa_id == 10152446)).one()
    assert "\u00c3" not in accord.summary
    assert "\u00c2" not in accord.summary
    models = set(session.scalars(select(CommunicationVehicle.model)))
    assert "C-MAX HYBRID" in models
    assert not any(m.startswith("REDUNDANT") for m in models)


def test_rerun_changes_nothing(engine: Engine, session: Session) -> None:
    nhtsa_communications.run(engine, FIXTURE)
    before = _counts(session)
    stamps = {c.nhtsa_id: c.updated_at for c in session.scalars(select(Communication))}

    stats = nhtsa_communications.run(engine, FIXTURE)

    assert (stats.rows_inserted, stats.rows_updated) == (0, 0)
    assert _counts(session) == before
    session.expire_all()
    assert stamps == {c.nhtsa_id: c.updated_at for c in session.scalars(select(Communication))}
    assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_a_changed_year_range_is_replaced_not_duplicated(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    nhtsa_communications.run(engine, FIXTURE)
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    shorter = [ln for ln in lines if "\tQ50\t2018\t" not in ln]
    path = tmp_path / "shorter.txt"
    path.write_text("\n".join(shorter) + "\n", encoding="utf-8", newline="")

    nhtsa_communications.run(engine, path)

    assert _vehicles(session, Q50_ID) == [("Q50", 2016, 2017), ("Q60", 2017, 2018)]


def _load(engine: Engine, rows: list[CommRow], *, full_load: bool) -> None:
    with track_run(engine, nhtsa_communications.RUN_SOURCE) as stats, engine.begin() as conn:
        load_communications(conn, rows, stats, full_load=full_load)


def test_full_load_retires_missing_bulletins(engine: Engine, session: Session) -> None:
    rows, _ = _parse()
    _load(engine, rows, full_load=True)
    kept = [r for r in rows if r.nhtsa_id != 10086288]

    _load(engine, kept, full_load=True)

    session.expire_all()
    retired = {c.nhtsa_id for c in session.scalars(select(Communication)) if c.retired_at}
    assert retired == {10086288}

    _load(engine, rows, full_load=True)  # it comes back
    session.expire_all()
    assert not any(c.retired_at for c in session.scalars(select(Communication)))


def test_a_partial_load_retires_nothing(engine: Engine, session: Session) -> None:
    rows, _ = _parse()
    _load(engine, rows, full_load=True)

    _load(engine, [r for r in rows if r.nhtsa_id == Q50_ID], full_load=False)

    session.expire_all()
    assert not any(c.retired_at for c in session.scalars(select(Communication)))


def test_row_count_guard_blocks_a_much_smaller_file(engine: Engine, session: Session) -> None:
    rows, _ = _parse()
    with Session(engine) as setup, setup.begin():
        setup.add(
            IngestionRun(source=nhtsa_communications.RUN_SOURCE, status="succeeded", rows_read=100)
        )

    with pytest.raises(IngestError, match="previous run had 100"):
        _load(engine, rows, full_load=True)

    assert _counts(session) == (0, 0)


def test_run_re_keys_with_aliases_applied(engine: Engine, session: Session, tmp_path: Path) -> None:
    alias_file = tmp_path / "aliases.csv"
    alias_file.write_text(
        "make,model,canonical_make,canonical_model\nINFINITI,Q50 HYBRID,INFINITI,Q50\n",
        encoding="utf-8",
    )
    aliases.run(engine, alias_file)

    nhtsa_communications.run(engine, FIXTURE)

    hybrid = session.scalars(
        select(CommunicationVehicle).where(CommunicationVehicle.model == "Q50 HYBRID")
    ).one()
    assert (hybrid.raw_model_key, hybrid.model_key) == ("Q50HYBRID", "Q50")
    assert hybrid.make_key == "INFINITI"


def test_stale_file_logs_a_warning(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="carhub.pipeline.nhtsa_communications"):
        stats = nhtsa_communications.run(engine, FIXTURE)

    assert stats.rows_inserted > 0  # the run still succeeds
    assert any("newest manufacturer communication" in r.getMessage() for r in caplog.records)


def test_a_fresh_file_logs_no_warning(engine: Engine, caplog: pytest.LogCaptureFixture) -> None:
    nhtsa_communications.run(engine, FIXTURE)
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger="carhub.pipeline.nhtsa_communications"):
        nhtsa_communications.warn_if_stale(engine, date(2025, 3, 1))

    assert not caplog.records


def test_every_component_of_a_communication_is_kept(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    q50 = [ln for ln in lines if ln.startswith(str(Q50_ID)) and "\tQ50\t201" in ln]
    fields = q50[1].split("\t")
    fields[10] = "POWER TRAIN"
    q50[1] = "\t".join(fields)
    path = tmp_path / "multi.txt"
    path.write_text("\n".join(q50) + "\n", encoding="utf-8", newline="")

    nhtsa_communications.run(engine, path)
    nhtsa_communications.run(engine, path)

    comm = session.scalars(select(Communication)).one()
    assert comm.components == "ENGINE | POWER TRAIN"


class _FakeDownload:
    def __init__(self, missing: set[str]) -> None:
        self.missing = missing
        self.asked: list[str] = []

    def __call__(self, url: str, dest: Path) -> Path:
        self.asked.append(url.rsplit("_", 1)[1])
        if url.rsplit("_", 1)[1] in self.missing:
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError(
                "missing", request=request, response=httpx.Response(404, request=request)
            )
        return dest


def test_a_new_year_without_its_file_yet_falls_back_to_the_previous_name(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    fake = _FakeDownload({"2025-2027.zip"})
    monkeypatch.setattr(nhtsa_communications, "download", fake)

    with caplog.at_level(logging.WARNING, logger="carhub.pipeline.nhtsa_communications"):
        paths = nhtsa_communications._download_chunks(tmp_path, date(2027, 1, 2))

    assert fake.asked[-2:] == ["2025-2027.zip", "2025-2026.zip"]
    assert len(paths) == 5
    assert any("not published yet" in r.getMessage() for r in caplog.records)


def test_a_missing_older_file_is_still_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(nhtsa_communications, "download", _FakeDownload({"2015-2019.zip"}))

    with pytest.raises(httpx.HTTPStatusError):
        nhtsa_communications._download_chunks(tmp_path, date(2027, 1, 2))


def test_a_missing_newest_file_within_the_first_year_is_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(nhtsa_communications, "download", _FakeDownload({"2025-2026.zip"}))

    with pytest.raises(httpx.HTTPStatusError):
        nhtsa_communications._download_chunks(tmp_path, date(2026, 6, 1))
