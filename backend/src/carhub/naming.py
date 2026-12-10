"""Normalizing vehicle make and model names.

Sources spell the same vehicle differently ("F-150" vs "F150", "Mercedes Benz" vs
"MERCEDES-BENZ"). Display names are tidied with :func:`clean_name`; matching uses
:func:`name_key`, which keeps only letters and digits.
"""

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")
_NON_ALNUM = re.compile(r"[^0-9A-Z]")


def clean_name(value: str) -> str:
    """Upper-case, trim and collapse internal whitespace."""
    return _WHITESPACE.sub(" ", value).strip().upper()


def name_key(value: str) -> str:
    """Matching key: upper-case ASCII letters and digits only (accents are dropped)."""
    ascii_only = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return _NON_ALNUM.sub("", ascii_only.upper())
