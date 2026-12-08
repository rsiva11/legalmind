
import re
import unicodedata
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


def norm(text: str) -> str:
    """Normalize formatting for quote matching without changing wording."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCT).casefold()
    return re.sub(r"\s+", " ", text).strip()


def good_refs(refs: list[T], lookup: dict[str, str]) -> list[T]:
    """Keep only refs with an existing label and a non-empty exact quote match."""
    valid = []

    for ref in refs:
        if not ref.label or ref.label not in lookup:
            continue

        quote = norm(ref.quote)
        if quote and quote in lookup[ref.label]:
            valid.append(ref)

    return valid


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "sixty": 60, "ninety": 90,
}

_DIGITS = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_WORD_NUM = re.compile(
    r"\b(" + "|".join(NUMBER_WORDS) + r")\b",
    re.I,
)


def numbers_in(text: str) -> set[float]:
    """Extract digits and supported number words."""
    found = {
        float(m.group(0).replace(",", ""))
        for m in _DIGITS.finditer(text)
    }
    found |= {
        float(NUMBER_WORDS[m.group(1).lower()])
        for m in _WORD_NUM.finditer(text)
    }
    return found
