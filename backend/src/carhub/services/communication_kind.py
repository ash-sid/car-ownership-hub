"""Decide what kind of communication an NHTSA record is.

NHTSA's own type is a weak signal: the Infiniti Q50 turbocharger warranty extension is
filed as a plain "Service Bulletin/Repair Instructions". So the type is read first, and
the wording of the text second. ``source`` records which one decided, so pages can say
"May be a warranty extension" only when it came from wording.

Kinds:
  extension  a manufacturer program that pays for a repair (warranty or coverage
             extension, customer satisfaction or support program, goodwill program)
  campaign   a service campaign by NHTSA's type
  admin      paperwork around programs: newsletters, claim forms, reimbursement forms,
             labour schedules, dealer notifications of recalls
  bulletin   everything else, including ordinary repair procedures
"""

import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal["extension", "campaign", "bulletin", "admin"]
Source = Literal["type", "text"]

# How much of the text to read. Programs say what they are up front; reading further
# only finds passing mentions in ordinary procedures (a labour-time table, a note that
# a customer satisfaction program exists). Paperwork announces itself even sooner.
EXTENSION_CHARS = 400
ADMIN_CHARS = 200

_STARS = re.compile(r"\*+")
_WHITESPACE = re.compile(r"\s+")

ADMIN_PATTERNS = (
    r"newsletter",
    r"\btech(?:nical)? talk\b",
    r"reimbursement (?:request )?form",
    r"\bclaim (?:form|submission)\b",
    r"\bwarranty claim\b",
    r"\bclaims? (?:changes?|system)\b",
    r"\blabou?r (?:allowance|time)s? (?:schedule|guide)\b",
    r"\bself[- ]authori[sz]ed\b",
    r"\bgoodwill program guidelines?\b",
    r"\bwarranty guidelines?\b",
    r"\balternate transportation\b",
    r"\bpre-?authori[sz]ation\b",
    r"\brecall completion\b",
)

# NHTSA types dealer notices of recalls as warranty programs. In other types a "dealer
# notification" can announce a real campaign, so this only applies to the warranty type.
ADMIN_WHEN_TYPED_WARRANTY = (r"\bdealer notification\b",)

EXTENSION_PATTERNS = (
    r"\bwarranty extension\b",
    r"\bextend(?:s|ed|ing)?\b[^.]{0,60}?\bwarranty\b",
    r"\bcoverage extension\b",
    r"\bextended coverage\b",
    r"\bspecial coverage\b",
    r"\bpolicy extension\b",
    r"\bcustomer satisfaction program\b",
    r"\bcustomer support program\b",
    r"\bgoodwill program\b",
    r"\bext(?:ended)? ltd wty\b",
)

# Wording that mentions an extended warranty without announcing one: guidance that a paid
# extended warranty does not apply, options for buying one, or a note that wording was
# removed from a letter. Checked before EXTENSION_PATTERNS.
NOT_AN_EXTENSION_PATTERNS = (
    r"\bextended warranty (?:does not|options?|verbiage|contracts?|plans?)\b",
    r"\b(?:vip|paid|purchased|optional) extended warranty\b",
    r"\bany applicable (?:active )?extended warranty\b",
)

_ADMIN = re.compile("|".join(ADMIN_PATTERNS), re.IGNORECASE)
_ADMIN_WARRANTY = re.compile("|".join((*ADMIN_PATTERNS, *ADMIN_WHEN_TYPED_WARRANTY)), re.IGNORECASE)
_EXTENSION = re.compile("|".join(EXTENSION_PATTERNS), re.IGNORECASE)
_NOT_EXTENSION = re.compile("|".join(NOT_AN_EXTENSION_PATTERNS), re.IGNORECASE)


@dataclass(frozen=True)
class Classification:
    kind: Kind
    source: Source


def _clean(summary: str) -> str:
    return _WHITESPACE.sub(" ", _STARS.sub(" ", summary)).strip()


def classify(raw_type: str, summary: str) -> Classification:
    """Classify one communication from NHTSA's type and its text."""
    kind_type = _WHITESPACE.sub(" ", raw_type).strip().lower()
    text = _clean(summary)
    admin_head = text[:ADMIN_CHARS]

    if kind_type.startswith("warranty"):
        is_admin = _ADMIN_WARRANTY.search(admin_head) is not None
        return Classification("admin" if is_admin else "extension", "type")
    if kind_type == "service campaign":
        return Classification("campaign", "type")
    if _ADMIN.search(admin_head):
        return Classification("admin", "text")
    head = text[:EXTENSION_CHARS]
    if _EXTENSION.search(_NOT_EXTENSION.sub(" ", head)):
        return Classification("extension", "text")
    return Classification("bulletin", "type")
