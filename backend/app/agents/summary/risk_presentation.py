"""Reader-facing labels; never use these to evaluate or identify rules."""
from __future__ import annotations

import re

_TITLES = {
    "short non-renewal notice": "Notice needed to prevent automatic renewal",
    "long payment period": "Time allowed for payment",
    "governing law outside approved jurisdictions": "Law that governs the contract",
    "long initial term": "Length of the initial contract",
    "very long termination notice (lock-in)": "Notice needed to end the contract",
}
_OUTCOMES = {
    "triggered": "Risk identified",
    "not_triggered": "No issue found in this check",
    "unassessed": "Not enough information",
    "needs_review": "Needs review",
    "not_applicable": "Does not apply",
}
_REASONS = {
    "Excluded by an explicitly configured, evidence-supported applicability condition.":
        "The contract evidence shows that this check does not apply.",
    "Required contractual information was not established in available evidence.":
        "The available contract evidence does not confirm the information needed for this check.",
    "Required evidence is missing, withheld or not sufficiently verified; review the original contract.":
        "We could not verify the information needed for this check. Review the original contract.",
}
_ID_PREFIX = re.compile(r"^RK-\d+\s*[\u2013\u2014:-]\s*", re.I)
_LEGACY_GAP = re.compile(r"^Risk rule RK-\d+\s*\((.+)\):\s*(.*)$", re.I | re.S)
_NAMED_GAP = re.compile(r"^Risk check:\s*(.+?)\s*[\u2013\u2014]\s*(.*)$", re.I | re.S)

def risk_title(name: str) -> str:
    value = _ID_PREFIX.sub("", str(name or "").strip()).strip()
    return _TITLES.get(value.casefold(), value or "Contract risk check")

def risk_outcome(value: str) -> str:
    return _OUTCOMES.get(value, "Outcome unavailable")

def risk_reason(value: str) -> str:
    value = str(value or "").strip()
    return _REASONS.get(value, value or "No explanation is available for this check.")

def risk_gap(title: str, reason: str) -> str:
    return f"Risk check: {risk_title(title)} — {risk_reason(reason)}"

def reader_risk_gap(text: str) -> str:
    # Only transform the generated risk-gap format, not arbitrary contract text.
    match = _LEGACY_GAP.fullmatch(text) or _NAMED_GAP.fullmatch(text)
    return risk_gap(*match.groups()) if match else text

def reader_risk_line(text: str) -> str:
    # Keep the original evidence and detail; translate only the heading.
    for name, title in _TITLES.items():
        match = re.match(r"^(HIGH|MEDIUM|LOW|CRITICAL) risk: " + re.escape(name) + r"\.", text, re.I)
        if match:
            return f"{match.group(1).title()} risk: {title}." + text[match.end():]
    return text
