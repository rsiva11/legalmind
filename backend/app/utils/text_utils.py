
"""Deterministic text normalization and evidence validation."""

import re
import unicodedata

from decimal import Decimal, InvalidOperation
from typing import TypeVar


T = TypeVar("T")


_PUNCT = str.maketrans({
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
    "–": "-",
    "—": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2015": "-",
    "\u2212": "-",
})


_WHITESPACE = re.compile(r"\s+")

_EVIDENCE_LABEL = re.compile(r"^E\d+$")


def norm(text: str) -> str:
    """Normalize formatting without rewriting substantive wording."""

    text = unicodedata.normalize(
        "NFKC",
        text,
    ).translate(_PUNCT).casefold()

    return _WHITESPACE.sub(
        " ",
        text,
    ).strip()


def _valid_ref(
    ref: T,
    lookup: dict[str, str],
) -> bool:
    """Validate an individual evidence reference."""

    label = getattr(ref, "label", None)
    quote = getattr(ref, "quote", None)

    if not isinstance(label, str):
        return False

    if not _EVIDENCE_LABEL.fullmatch(label):
        return False

    if label not in lookup:
        return False

    if not isinstance(quote, str):
        return False

    normalized_quote = norm(quote)

    if not normalized_quote:
        return False

    source = lookup[label]

    if not isinstance(source, str):
        return False

    return normalized_quote in source


def good_refs(
    refs: list[T],
    lookup: dict[str, str],
) -> list[T]:
    """Return individually grounded evidence references.

    Retains the existing filtering interface for callers
    that intentionally permit individual reference recovery.
    """

    return [
        ref
        for ref in refs
        if _valid_ref(ref, lookup)
    ]


def strict_refs(
    refs: list[T],
    lookup: dict[str, str],
) -> list[T]:
    """Validate an evidence group atomically.

    A finding is retained only when every supplied reference
    passes deterministic grounding.

    This prevents an invalid reference from being silently
    removed while the associated finding remains accepted.

    Individual quote matching does not establish semantic
    support or original quotation continuity.
    """

    if not refs:
        return []

    if not all(
        _valid_ref(ref, lookup)
        for ref in refs
    ):
        return []

    return list(refs)


def contiguous_quote_matches(
    label: str,
    fragments: list[str],
    lookup: dict[str, str],
) -> bool:
    """Validate the reconstructed text of a split quotation.

    Fragments must be supplied in their original order.
    Their original characters, including whitespace at
    split boundaries, must be preserved.
    """

    if not isinstance(label, str):
        return False

    if not _EVIDENCE_LABEL.fullmatch(label):
        return False

    if label not in lookup:
        return False

    if not fragments:
        return False

    if any(
        not isinstance(fragment, str)
        or not fragment.strip()
        for fragment in fragments
    ):
        return False

    reconstructed = norm(
        "".join(fragments)
    )

    if not reconstructed:
        return False

    return reconstructed in lookup[label]


NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}


_DIGITS = re.compile(
    r"(?<!\d)"
    r"(?:"
    r"\d{1,3}(?:,\d{3})+"
    r"|"
    r"\d{1,2}(?:,\d{2})*,\d{3}"
    r"|"
    r"\d+"
    r")"
    r"(?:\.\d+)?"
    r"(?![\d,]\d)"
)


_WORD_NUM = re.compile(
    r"\b("
    + "|".join(NUMBER_WORDS)
    + r")\b",
    re.IGNORECASE,
)


def decimal_numbers_in(
    text: str,
) -> set[Decimal]:
    """Extract supported numerical values without float rounding.

    Supports ordinary decimal numbers, Western thousands
    separators, Indian digit grouping and individual
    supported number words.

    This is a lexical grounding check, not a financial
    calculation or interpretation of contractual quantities.
    """

    normalized = norm(text)

    found: set[Decimal] = set()

    for match in _DIGITS.finditer(normalized):

        raw = match.group(0).replace(",", "")

        try:
            number = Decimal(raw)

        except InvalidOperation:
            continue

        if number.is_finite():
            found.add(number)

    for match in _WORD_NUM.finditer(normalized):

        word = match.group(1).lower()

        found.add(
            Decimal(NUMBER_WORDS[word])
        )

    return found


def numbers_in(
    text: str,
) -> set[float]:
    """Preserve the existing numerical extraction interface."""

    return {
        float(number)
        for number in decimal_numbers_in(text)
    }


def supports_numbers(
    value: str | None,
    evidence_text: str,
) -> bool:
    """Check whether extracted numerical values occur in evidence."""

    if not value:
        return True

    required = decimal_numbers_in(value)

    if not required:
        return True

    available = decimal_numbers_in(
        evidence_text
    )

    return required.issubset(available)
