
"""Explicit jurisdiction matching for registered legal sources."""

import re


_JURISDICTION_ALIASES = {
    "IN": frozenset({
        "in",
        "india",
        "republic of india",
        "indian",
    }),
}


_JURISDICTION_NAMES = {
    "IN": "India",
}


def _normalize(value: str) -> str:
    return " ".join(
        value.strip().casefold().split()
    )


def jurisdiction_matches(
    requested: str | None,
    registered: str,
) -> bool:
    """Match an explicit jurisdiction without guessing equivalence."""

    if requested is None:
        return True

    code = requested.strip().upper()

    if not re.fullmatch(r"[A-Z]{2}", code):
        return False

    accepted = _JURISDICTION_ALIASES.get(
        code,
        frozenset({code.casefold()}),
    )

    return _normalize(registered) in accepted


def jurisdiction_name(
    jurisdiction: str,
) -> str:
    """Return a known display name or the explicit jurisdiction code."""

    code = jurisdiction.strip().upper()

    if not re.fullmatch(r"[A-Z]{2}", code):
        raise ValueError(
            "Invalid jurisdiction code"
        )

    return _JURISDICTION_NAMES.get(
        code,
        code,
    )
