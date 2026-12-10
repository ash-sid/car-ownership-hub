import io
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from carhub.models import ModelAlias, Recall
from carhub.pipeline import aliases, tc_recalls

TC_FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "tc_recalls_sample.csv"
HEADER = "make,model,canonical_make,canonical_model\n"


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "aliases.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def test_parse_merges_spellings_and_drops_no_ops() -> None:
    rows = aliases.parse(
        io.StringIO(
            HEADER
            + "Mercedes-Benz,C 300,MERCEDES-BENZ,C CLASS\n"
            + "MERCEDES-BENZ,C300,MERCEDES-BENZ,C-Class\n"
            + "CHEVY,,CHEVROLET,\n"
            + "HONDA,CR-V,HONDA,CRV\n"
        )
    )
    keys = {(r.make_key, r.model_key, r.canonical_make_key, r.canonical_model_key) for r in rows}
    assert keys == {
        ("MERCEDESBENZ", "C300", "MERCEDESBENZ", "CCLASS"),
        ("CHEVY", None, "CHEVROLET", None),
    }


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("FORD,F-250 SD,FORD,F-250 SUPER DUTY\nFORD,F250SD,FORD,F-350\n", "conflicting"),
        ("FORD,F-250 SD,FORD,\n", "both be set or both blank"),
        (",F-250,FORD,F-250\n", "required"),
    ],
)
def test_parse_rejects_invalid_rows(body: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        aliases.parse(io.StringIO(HEADER + body))


def test_parse_rejects_wrong_header() -> None:
    with pytest.raises(ValueError, match="must have columns"):
        aliases.parse(io.StringIO("a,b\n"))


def test_bundled_alias_file_is_valid() -> None:
    with aliases.DEFAULT_FILE.open(encoding="utf-8", newline="") as fh:
        rows = aliases.parse(fh)
    assert len(rows) > 100


def test_loading_aliases_rekeys_existing_recalls(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    tc_recalls.run(engine, TC_FIXTURE)
    alias_file = _write(tmp_path, "MERCEDES-BENZ,GLE 350,MERCEDES-BENZ,GLE CLASS\n")

    stats = aliases.run(engine, alias_file)

    assert (stats.rows_read, stats.rows_inserted, stats.rows_updated) == (1, 1, 1)
    benz = session.scalars(select(Recall).where(Recall.campaign_number == "2024004")).one()
    assert (benz.raw_make_key, benz.raw_model_key) == ("MERCEDESBENZ", "GLE350")
    assert (benz.make_key, benz.model_key) == ("MERCEDESBENZ", "GLECLASS")
    assert benz.model == "GLE 350"  # display name keeps the source spelling


def test_reloading_replaces_the_alias_table(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    tc_recalls.run(engine, TC_FIXTURE)
    aliases.run(engine, _write(tmp_path, "MERCEDES-BENZ,GLE 350,MERCEDES-BENZ,GLE CLASS\n"))

    stats = aliases.run(engine, _write(tmp_path, "CHEVY,,CHEVROLET,\n"))

    assert stats.rows_updated == 1  # the GLE recall goes back to its raw key
    assert session.scalars(select(ModelAlias.make_key)).all() == ["CHEVY"]
    benz = session.scalars(select(Recall).where(Recall.campaign_number == "2024004")).one()
    assert benz.model_key == "GLE350"


def test_new_recalls_get_canonical_keys_on_ingest(
    engine: Engine, session: Session, tmp_path: Path
) -> None:
    aliases.run(engine, _write(tmp_path, "MERCEDES-BENZ,GLE 350,MERCEDES-BENZ,GLE CLASS\n"))

    tc_recalls.run(engine, TC_FIXTURE)

    benz = session.scalars(select(Recall).where(Recall.campaign_number == "2024004")).one()
    assert benz.model_key == "GLECLASS"


def test_make_alias_applies_before_model_alias(engine: Engine, tmp_path: Path) -> None:
    aliases.run(
        engine,
        _write(tmp_path, "M-B,,MERCEDES-BENZ,\nMERCEDES-BENZ,C300,MERCEDES-BENZ,C CLASS\n"),
    )
    with engine.connect() as conn:
        resolve = text("SELECT make_key, model_key FROM canonical_vehicle_key(:make, :model)")
        assert tuple(conn.execute(resolve, {"make": "MB", "model": "C300"}).one()) == (
            "MERCEDESBENZ",
            "CCLASS",
        )
        assert tuple(conn.execute(resolve, {"make": "MB", "model": "SPRINTER"}).one()) == (
            "MERCEDESBENZ",
            "SPRINTER",
        )
        assert tuple(conn.execute(resolve, {"make": "HONDA", "model": "CIVIC"}).one()) == (
            "HONDA",
            "CIVIC",
        )
