
import re

from app.schemas.document import Chunk, ChunkMetadata


MONTHS = (
    r"(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)"
)

DATE_PATTERNS = [
    re.compile(rf"\b{MONTHS}\s+\d{{1,2}},?\s+\d{{4}}\b"),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTHS},?\s+\d{{4}}\b"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{4}\b"),
]

MONEY = re.compile(
    r"(?:(?:USD|INR|EUR|GBP|Rs\.?|₹|€|£|\$)\s?\d[\d,]*(?:\.\d+)?"
    r"(?:\s?(?:million|billion|crore|lakh))?)",
    re.I,
)

# Supports common written-out contract durations, including:
# 30 days, thirty days, thirty (30) days, twelve (12) months,
# one year and twenty-one business days.
NUMBER_WORD = (
    r"(?:"
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|"
    r"twenty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"thirty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"forty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"fifty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"sixty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"seventy(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"eighty(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"ninety(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
    r")"
)

DURATION_STRICT = re.compile(
    rf"\b(?:"
    rf"\d+(?:\s*\(\d+\))?"
    rf"|{NUMBER_WORD}(?:\s*\(\d+\))?"
    rf")\s+"
    rf"(?:calendar\s+|business\s+|working\s+)?"
    rf"(?:days?|weeks?|months?|years?)\b",
    re.I,
)

CLAUSE_KEYWORDS: dict[str, list[str]] = {
    "termination": ["terminat", "expir", "notice period"],
    "confidentiality": ["confidential", "non-disclosure", "nondisclosure"],
    "payment": [
        "payment",
        "pay",
        "paid",
        "payable",
        "invoice",
        "fees",
        "compensation",
    ],
    "liability": [
        "liabilit",
        "liable",
        "liabilities",
        "limitation of liability",
        "consequential damages",
    ],
    "indemnity": ["indemnif", "hold harmless"],
    "renewal": ["renew", "auto-renew", "extension of term"],
    "governing_law": [
        "governing law",
        "jurisdiction",
        "governed by the laws",
    ],
    "dispute_resolution": [
        "arbitration",
        "dispute resolution",
        "mediation",
    ],
    "intellectual_property": [
        "intellectual property",
        "copyright",
        "patent",
    ],
    "force_majeure": ["force majeure"],
    "data_protection": [
        "personal data",
        "data protection",
        "gdpr",
    ],
    "warranties": [
        "warrant",
        "warranty",
        "warranties",
        "representation",
        "representations",
    ],
    "notices": [
        "notice",
        "notices",
        "written notice",
        "notice address",
    ],
}


def _find_all(patterns: list[re.Pattern], text: str) -> list[str]:
    found: list[str] = []

    for pattern in patterns:
        found.extend(
            match.group(0).strip()
            for match in pattern.finditer(text)
        )

    return list(dict.fromkeys(found))


def extract_metadata(text: str) -> ChunkMetadata:
    lower = text.lower()

    clause_types = [
        name
        for name, words in CLAUSE_KEYWORDS.items()
        if any(word in lower for word in words)
    ]

    return ChunkMetadata(
        clause_types=clause_types,
        dates=_find_all(DATE_PATTERNS, text),
        money=_find_all([MONEY], text),
        durations=_find_all([DURATION_STRICT], text),
    )


def enrich_chunks(chunks: list[Chunk]) -> list[Chunk]:
    return [
        chunk.model_copy(
            update={"metadata": extract_metadata(chunk.text)}
        )
        for chunk in chunks
    ]
