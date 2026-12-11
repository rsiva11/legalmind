"""Coverage-aware deterministic compliance-rule evaluation."""

import logging
import math
import re
from collections import Counter
from pathlib import Path

import yaml
from pydantic import TypeAdapter

from app.agents.contract.schemas import ContractAnalysis
from app.config import get_settings
from app.schemas.compliance import (
    ComplianceFinding,
    ComplianceRule,
    DurationValue,
)
from app.utils.text_utils import NUMBER_WORDS as _WORDS


logger = logging.getLogger(__name__)


NOT_FOUND_DETAIL = (
    "Not found in the retrieved evidence. "
    "This does not establish that the contract lacks "
    "the required provision. Targeted review is required."
)

INCOMPLETE_DETAIL = (
    "The required contractual information could not "
    "be established because extraction or evidence "
    "coverage is incomplete. Manual review is required."
)

_UNIT_DAYS = {
    "day": 1.0,
    "week": 7.0,
    "month": 365.25 / 12,
    "year": 365.25,
}

_QUALIFIER = r"(business\s+|working\s+|calendar\s+)?"
_UNIT = r"(day|week|month|year)s?\b"

_DIGITS = re.compile(
    rf"(?<![\w.,+-])(\d+(?:\.\d+)?)\)?"
    rf"[\s-]+{_QUALIFIER}{_UNIT}",
    re.I,
)

_WORD_NUM = re.compile(
    rf"\b({'|'.join(re.escape(word) for word in _WORDS)})"
    rf"[\s-]+{_QUALIFIER}{_UNIT}",
    re.I,
)


def load_rules(
    directory: Path | None = None,
) -> list[ComplianceRule]:
    base = Path(
        directory or get_settings().policies_dir
    )

    if not base.is_dir():
        raise FileNotFoundError(
            f"Policies folder not found: {base.resolve()}"
        )

    rules: list[ComplianceRule] = []
    adapter = TypeAdapter(list[ComplianceRule])

    for path in sorted(base.iterdir()):
        if path.suffix not in {".yaml", ".yml"}:
            continue

        data = yaml.safe_load(
            path.read_text(encoding="utf-8")
        ) or []

        if not isinstance(data, list):
            raise ValueError(
                f"{path.name}: expected a list of rules"
            )

        rules.extend(adapter.validate_python(data))

    duplicates = [
        identifier
        for identifier, count in Counter(
            rule.id for rule in rules
        ).items()
        if count > 1
    ]

    if duplicates:
        raise ValueError(
            f"Duplicate rule ids: {duplicates}"
        )

    return rules


def parse_duration_days(
    text: str,
) -> tuple[float | None, str]:
    """Return an approximate calendar-day value or a reason."""

    if not isinstance(text, str) or not text.strip():
        return None, "duration value is empty"

    found: set[tuple[float, str, str]] = set()

    for match in _DIGITS.finditer(text):
        amount = float(match.group(1))
        qualifier = (
            match.group(2) or ""
        ).strip().lower()
        unit = match.group(3).lower()

        found.add((amount, qualifier, unit))

    for match in _WORD_NUM.finditer(text):
        amount = float(
            _WORDS[match.group(1).lower()]
        )
        qualifier = (
            match.group(2) or ""
        ).strip().lower()
        unit = match.group(3).lower()

        found.add((amount, qualifier, unit))

    if not found:
        return None, "no duration found in the value"

    if len(found) != 1:
        return None, "multiple durations require interpretation"

    amount, qualifier, unit = next(iter(found))

    if not math.isfinite(amount) or amount < 0:
        return None, "invalid duration amount"

    if qualifier in {"business", "working"}:
        return None, (
            "business or working days cannot be "
            "converted reliably to calendar days"
        )

    days = amount * _UNIT_DAYS[unit]

    if not math.isfinite(days):
        return None, "invalid converted duration"

    return days, ""


def _rule_days(value: DurationValue) -> float:
    days = (
        value.amount
        * _UNIT_DAYS[value.unit.rstrip("s")]
    )

    if not math.isfinite(days):
        raise ValueError("Invalid rule duration")

    return days


def _coverage_is_incomplete(
    analysis: ContractAnalysis,
) -> bool:
    """Identify known extraction limitations.

    Supports the committed ContractAnalysis schema
    and optional future completeness metadata.
    """

    if analysis.context_truncated:
        return True

    if analysis.dropped_unverified > 0:
        return True

    if not analysis.evidence_labels:
        return True

    completeness = getattr(
        analysis,
        "completeness",
        None,
    )

    if completeness is None:
        return True

    if getattr(
        completeness,
        "status",
        None,
    ) != "complete":
        return True

    return False


def _missing_status(
    analysis: ContractAnalysis,
) -> tuple[str, str]:
    if _coverage_is_incomplete(analysis):
        return "needs_review", INCOMPLETE_DETAIL

    return "not_found", NOT_FOUND_DETAIL


def evaluate_rule(
    rule: ComplianceRule,
    analysis: ContractAnalysis,
) -> ComplianceFinding:
    """Evaluate one governed rule using available evidence."""

    def make(
        status,
        detail: str,
        evidence=None,
    ) -> ComplianceFinding:
        return ComplianceFinding(
            rule_id=rule.id,
            rule_name=rule.name,
            source=rule.source,
            severity=rule.severity,
            status=status,
            detail=detail,
            evidence=list(evidence or []),
        )

    if rule.check == "clause_present":
        matches = [
            clause
            for clause in analysis.clauses
            if clause.clause_type == rule.clause_type
            and clause.evidence
            and clause.summary.strip()
        ]

        if matches:
            return make(
                "compliant",
                f"A {rule.clause_type} clause was found",
                matches[0].evidence,
            )

        status, detail = _missing_status(analysis)

        return make(status, detail)

    fact = getattr(analysis, rule.field)

    if (
        fact is None
        or not fact.evidence
        or not fact.value.strip()
    ):
        status, detail = _missing_status(analysis)

        return make(status, detail)

    if rule.check == "field_present":
        return make(
            "compliant",
            f"{rule.field.replace('_', ' ')} was found",
            fact.evidence,
        )

    if rule.check == "value_in_list":
        for allowed in rule.value:
            if re.search(
                rf"\b{re.escape(allowed)}\b",
                fact.value,
                re.I,
            ):
                return make(
                    "compliant",
                    (
                        f"Found '{fact.value}', "
                        f"which matches '{allowed}'"
                    ),
                    fact.evidence,
                )

        return make(
            "non_compliant",
            (
                f"Found '{fact.value}'; approved values "
                f"are {', '.join(rule.value)}"
            ),
            fact.evidence,
        )

    days, reason = parse_duration_days(fact.value)

    if days is None:
        return make(
            "needs_review",
            f"Could not judge '{fact.value}': {reason}",
            fact.evidence,
        )

    required = _rule_days(rule.value)

    if rule.check == "duration_at_least":
        ok = days >= required - 1e-6
        comparison = "at least"

    elif rule.check == "duration_at_most":
        ok = days <= required + 1e-6
        comparison = "at most"

    else:
        raise ValueError(
            f"Unsupported rule check: {rule.check}"
        )

    detail = (
        f"Found '{fact.value}' "
        f"({days:g} approximate calendar days); "
        f"requires {comparison} "
        f"{required:g} approximate calendar days"
    )

    return make(
        "compliant" if ok else "non_compliant",
        detail,
        fact.evidence,
    )


def evaluate(
    analysis: ContractAnalysis,
    rules: list[ComplianceRule],
) -> list[ComplianceFinding]:
    """Evaluate all configured compliance rules."""

    findings = [
        evaluate_rule(rule, analysis)
        for rule in rules
    ]

    logger.info(
        "Compliance evaluated: %s",
        dict(
            Counter(
                finding.status
                for finding in findings
            )
        ),
    )

    return findings
