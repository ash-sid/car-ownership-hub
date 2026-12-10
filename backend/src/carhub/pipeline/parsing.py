"""Small helpers shared by the source parsers."""

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class SkipCounter:
    """Counts source rows a parser had to drop, by reason."""

    total: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.total += 1
        self.reasons[reason] = self.reasons.get(reason, 0) + 1


def blank_to_none(value: str | None) -> str | None:
    """Strip a field and normalize line endings to ``\\n``; empty strings become None."""
    if value is None:
        return None
    stripped = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    return stripped or None


def parse_int(value: str | None) -> int | None:
    """Parse integers that may be written as floats ("1975.0") or be blank."""
    text = blank_to_none(value)
    if text is None:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def parse_date(value: str | None, fmt: str) -> date | None:
    """Parse a date in ``fmt``; blanks, zero dates and bad values become None."""
    text = blank_to_none(value)
    if text is None or set(text) <= {"0", "-"}:
        return None
    try:
        return datetime.strptime(text, fmt).date()
    except ValueError:
        return None
