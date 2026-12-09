
"""Apply verified deterministic evaluations to workflow state."""

import logging
import time

from app.agents.base_agent import AgentResult, AgentUsage
from app.agents.verification.recomputation import (
    recompute_verified_reports,
)
from app.orchestration.state import WorkflowState
from app.schemas.compliance import ComplianceRule
from app.schemas.risk import RiskRule


logger = logging.getLogger(__name__)


def apply_verified_evaluation(
    state: WorkflowState,
    *,
    compliance_rules: list[ComplianceRule],
    risk_rules: list[RiskRule],
) -> bool:
    """Recompute rule results before summary generation.

    Fail closed if verified evaluation cannot be completed.
    Preserve original extraction and verification identifiers.
    """

    started = time.perf_counter()

    try:
        if state.contract is None:
            raise ValueError(
                "Contract analysis is required"
            )

        if state.verification is None:
            raise ValueError(
                "Verification report is required"
            )

        if (
            state.contract.document_id
            != state.document_id
        ):
            raise ValueError(
                "Contract document mismatch"
            )

        evaluation = recompute_verified_reports(
            analysis=state.contract,
            verification=state.verification,
            compliance=state.compliance,
            risk=state.risk,
            compliance_rules=compliance_rules,
            risk_rules=risk_rules,
        )

        verification = state.verification

        # The reports have now been evaluated again using
        # verified evidence. Do not apply stale rule-level
        # withholding decisions to the recomputed reports.
        updated_verification = verification.model_copy(
            update={
                "withheld_finding_ids": [],
            }
        )

        state.compliance = evaluation.compliance
        state.risk = evaluation.risk
        state.verification = updated_verification

        changed = len(
            evaluation.changed_finding_ids
        )

        if changed:
            state.warnings.append(
                f"{changed} configured check(s) were "
                "re-evaluated using verified contractual "
                "information."
            )

        logger.info(
            "Verified evaluation completed "
            "request_id=%s changed_findings=%d",
            state.request_id,
            changed,
        )

        return True

    except Exception as exc:
        logger.error(
            "Verified evaluation failed "
            "request_id=%s error_type=%s",
            state.request_id,
            type(exc).__name__,
        )

        state.compliance = None
        state.risk = None
        state.summary = None
        state.recommendations = []

        state.record_step(
            AgentResult(
                agent="verified_evaluation",
                status="failed",
                output=None,
                error_type=type(exc).__name__,
                duration_ms=int(
                    (
                        time.perf_counter()
                        - started
                    )
                    * 1000
                ),
                usage=AgentUsage(),
            ),
            fatal=True,
        )

        return False
