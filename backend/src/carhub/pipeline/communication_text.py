"""Cleaning for the text in NHTSA's manufacturer-communication files.

Those files mix encodings: a good share of the text is UTF-8 that was decoded as Latin-1
or cp1252 once or twice before NHTSA published it, which turns an apostrophe into
``â€™`` and an en dash into ``Ã¢Â€Â“``. Text that was already a question mark when
published cannot be recovered and is left as it is.
"""

import re

_WHITESPACE = re.compile(r"\s+")
# Banners such as "***** Retailer Announcement *****" and "***** What Retailers Should Do *****".
_BANNER = re.compile(r"\*{3,}[^*]*\*{3,}")
_STRAY_STARS = re.compile(r"\*{3,}")
_LEADING_LOWERCASE_WORD = re.compile(r"^[a-z]{4,} (?=\S)")
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
_MAX_REPAIR_ROUNDS = 2


def _undo_once(text: str) -> str | None:
    """One round of "UTF-8 decoded as Latin-1/cp1252", or None if text is not that."""
    for codec in ("latin-1", "cp1252"):
        try:
            repaired = text.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if len(repaired) < len(text):
            return repaired
    return None


def repair_text(s: str) -> str:
    """Undo text that was UTF-8 decoded as Latin-1 or cp1252 (up to two rounds), then
    collapse whitespace and strip. A round is kept only when the result is valid UTF-8
    and shorter, so clean text, including accented letters, passes through unchanged."""
    for _ in range(_MAX_REPAIR_ROUNDS):
        repaired = _undo_once(s)
        if repaired is None:
            break
        s = repaired
    return _WHITESPACE.sub(" ", s).strip()


def excerpt(summary: str, limit: int = 400) -> str:
    """A short, readable start of a communication's text.

    Removes banner runs, collapses whitespace and, when the text is longer than
    ``limit``, cuts at the last sentence end (or else the last word boundary) before it
    and appends an ellipsis.
    """
    text = _STRAY_STARS.sub(" ", _BANNER.sub(" ", summary))
    text = _WHITESPACE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    sentence_ends = [m.end() for m in _SENTENCE_END.finditer(window)]
    if sentence_ends and sentence_ends[-1] >= limit // 2:
        cut = window[: sentence_ends[-1]]
    else:
        cut = window[: window.rfind(" ")] if " " in window else window
    return cut.rstrip(" ,;:-") + "\u2026"


def tidy_model(raw: str) -> str:
    """Drop one leading all-lowercase word of four or more letters ("redundant QX50"
    becomes "QX50"). Names like iX, e-tron GT and rQ50 are left alone."""
    return _LEADING_LOWERCASE_WORD.sub("", raw, count=1)
