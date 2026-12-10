from datetime import date

import pytest

from carhub.pipeline.parsing import SkipCounter, blank_to_none, parse_date, parse_int


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  text ", "text"),
        ("Issue: \r\nline two\rline three", "Issue: \nline two\nline three"),
    ],
)
def test_blank_to_none(raw: str | None, expected: str | None) -> None:
    assert blank_to_none(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1975.0", 1975), ("42", 42), ("", None), (None, None), ("n/a", None), ("-9999.0", -9999)],
)
def test_parse_int(raw: str | None, expected: int | None) -> None:
    assert parse_int(raw) == expected


@pytest.mark.parametrize(
    ("raw", "fmt", "expected"),
    [
        ("20230314", "%Y%m%d", date(2023, 3, 14)),
        ("2023-03-14", "%Y-%m-%d", date(2023, 3, 14)),
        ("00000000", "%Y%m%d", None),
        ("20231399", "%Y%m%d", None),
        ("", "%Y%m%d", None),
    ],
)
def test_parse_date(raw: str, fmt: str, expected: date | None) -> None:
    assert parse_date(raw, fmt) == expected


def test_skip_counter_tracks_reasons() -> None:
    counter = SkipCounter()
    counter.skip("a")
    counter.skip("a")
    counter.skip("b")
    assert counter.total == 3
    assert counter.reasons == {"a": 2, "b": 1}
