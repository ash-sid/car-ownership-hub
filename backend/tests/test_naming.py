import pytest

from carhub.naming import clean_name, name_key


def test_clean_name_collapses_whitespace_and_uppercases() -> None:
    assert clean_name("  gle   350 \t") == "GLE 350"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("F-150", "F150"),
        ("f 150", "F150"),
        ("Mercedes-Benz", "MERCEDESBENZ"),
        ("CR-V", "CRV"),
        ("Citroën", "CITROEN"),
    ],
)
def test_name_key_keeps_only_letters_and_digits(raw: str, expected: str) -> None:
    assert name_key(raw) == expected
