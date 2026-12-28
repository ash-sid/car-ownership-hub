"""Cleaning of manufacturer-communication text, using real lines from NHTSA's files."""

import pytest

from carhub.pipeline.communication_text import excerpt, repair_text, tidy_model


def test_repair_text_fixes_double_encoded_quotes() -> None:
    # UTF-8 bytes of an en dash, decoded as Latin-1 twice (NHTSA ID 10152446).
    broken = "2013\u00c3\u00a2\u00c2\u0080\u00c2\u009314 Accord, 2014 Accord Plug-in"

    assert repair_text(broken) == "2013\u201314 Accord, 2014 Accord Plug-in"


def test_repair_text_fixes_single_encoded_apostrophes() -> None:
    # UTF-8 bytes of a right single quote, decoded once as Latin-1 (NHTSA ID 10152733).
    assert repair_text("(driver\u00e2\u0080\u0099s airbag area)") == "(driver\u2019s airbag area)"


def test_repair_text_fixes_the_cp1252_form_of_the_same_damage() -> None:
    assert repair_text("driver\u00e2\u20ac\u2122s side") == "driver\u2019s side"


@pytest.mark.parametrize(
    "clean",
    [
        "Plain ASCII text.",
        "Caf\u00e9 Pi\u00f1a, 100% sure",
        "Mazda\u2019s warranty \u2013 15 years",
        "2010 ? 2012 MY Tucsons",
    ],
)
def test_repair_text_leaves_clean_text_alone(clean: str) -> None:
    assert repair_text(clean) == clean


def test_repair_text_collapses_whitespace_and_strips() -> None:
    assert repair_text("  two\t\nlines   here \n") == "two lines here"


def test_excerpt_drops_the_retailer_banner() -> None:
    summary = (
        "***** Retailer Announcement ***** INFINITI is conducting a warranty extension. "
        "***** What Retailers Should Do ***** 1. Verify eligibility."
    )

    assert excerpt(summary) == (
        "INFINITI is conducting a warranty extension. 1. Verify eligibility."
    )


def test_excerpt_cuts_on_a_sentence_end_and_marks_the_cut() -> None:
    summary = "The turbocharger bearing may leak oil. " * 20

    result = excerpt(summary, limit=100)

    assert (
        result
        == "The turbocharger bearing may leak oil. The turbocharger bearing may leak oil.\u2026"
    )


def test_excerpt_cuts_at_a_word_when_there_is_no_sentence_end() -> None:
    result = excerpt("alpha beta gamma delta epsilon", limit=14)

    assert result == "alpha beta\u2026"


def test_excerpt_returns_short_text_unchanged() -> None:
    assert excerpt("Short text.") == "Short text."


def test_tidy_model_drops_leading_lowercase_word() -> None:
    assert tidy_model("redundant QX50") == "QX50"


@pytest.mark.parametrize("model", ["iX", "e-tron GT", "rQ50", "ID.4", "eNV200", "Q50", "SL 550"])
def test_tidy_model_keeps_ix_and_etron_style_names(model: str) -> None:
    assert tidy_model(model) == model
