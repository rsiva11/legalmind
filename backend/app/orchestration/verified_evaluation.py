"""Verified rule recomputation and workflow diagnostics."""

import logging
import time

from opentelemetry.trace import Status, StatusCode

from app.agents.base_agent import (
    AgentResult,
    AgentUsage,
)
from app.agents.verification.recomputation import (
    recompute_verified_reports,
)
from app.observability.tracing import trace_span
from app.orchestration.state import WorkflowState
from app.schemas.compliance import ComplianceRule
from app.schemas.risk import RiskRule


logger = logging.getLogger(__name__)


STEP_NAME = "verified_evaluation"


def _elapsed_ms(
    started: float,
) -> int:

    return max(
        0,
        int(
            (
                time.perf_counter()
                - started
            ) * 1000
        ),
    )


def _record_success(
    state: WorkflowState,
    started: float,
) -> None:

    state.record_step(
        AgentResult(
            agent=STEP_NAME,
            status="ok",
            output=None,
            error_type=None,
            duration_ms=_elapsed_ms(
                started
            ),
            usage=AgentUsage(),
        ),
        fatal=True,
    )


def _record_failure(
    state: WorkflowState,
    started: float,
    error_type: str,
) -> None:

    state.record_step(
        AgentResult(
            agent=STEP_NAME,
            status="failed",
            output=None,
            error_type=error_type,
            duration_ms=_elapsed_ms(
                started
            ),
            usage=AgentUsage(),
        ),
        fatal=True,
    )


def _validate_state(
    state: WorkflowState,
) -> None:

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

    if (
        state.verification.document_id
        != state.document_id
    ):

        raise ValueError(
            "Verification document mismatch"
        )

    for report in (
        state.compliance,
        state.risk,
    ):

        if (
            report is not None
            and report.document_id
            != state.document_id
        ):

            raise ValueError(
                "Assessment report document mismatch"
            )


def apply_verified_evaluation(
    state: WorkflowState,
    *,
    compliance_rules: list[ComplianceRule],
    risk_rules: list[RiskRule],
) -> bool:
    """Apply verified reports before summary and release.

    Original extraction and item identities remain unchanged.
    Failed recomputation never authorizes partial results.
    """

    started = time.perf_counter()

    try:

        with trace_span(
            "agent.verified_evaluation",
            attributes={
                "agent.name": STEP_NAME,
                "agent.operation": "recompute",
            },
        ) as span:

            _validate_state(
                state
            )

            evaluation = recompute_verified_reports(
                analysis=state.contract,

                verification=state.verification,

                compliance=state.compliance,

                risk=state.risk,

                compliance_rules=compliance_rules,

                risk_rules=risk_rules,
            )

            # Original rule-level withholding decisions
            # are superseded by verified recomputation.
            verification = state.verification.model_copy(
                update={
                    "withheld_finding_ids": [],
                }
            )

            changed = len(
                evaluation.changed_finding_ids
            )

            state.compliance = (
                evaluation.compliance
            )

            state.risk = (
                evaluation.risk
            )

            state.verification = (
                verification
            )

            if changed:

                state.warnings.append(
                    f"{changed} configured check(s) were "
                    "re-evaluated using verified contractual "
                    "information."
                )

            duration_ms = _elapsed_ms(
                started
            )

            span.set_attribute(
                "agent.status",
                "ok",
            )

            span.set_attribute(
                "agent.duration_ms",
                duration_ms,
            )

            span.set_attribute(
                "agent.llm_calls",
                0,
            )

            span.set_attribute(
                "agent.tokens",
                0,
            )

            span.set_status(
                Status(
                    StatusCode.OK
                )
            )

        _record_success(
            state,
            started,
        )

        logger.info(
            "Verified evaluation completed: "
            "request_id=%s changed_findings=%d "
            "retained_items=%d excluded_items=%d "
            "duration_ms=%d",
            state.request_id,
            changed,
            len(
                evaluation.projection.retained_item_ids
            ),
            len(
                evaluation.projection.excluded_item_ids
            ),
            _elapsed_ms(started),
        )

        return True

    except Exception as exc:

        error_type = type(exc).__name__

        logger.error(
            "Verified evaluation failed: "
            "request_id=%s error_type=%s",
            state.request_id,
            error_type,
        )

        # Fail closed. Do not release old or partially
        # recomputed reports following an evaluation failure.
        state.compliance = None
        state.risk = None
        state.summary = None
        state.recommendations = []

        _record_failure(
            state,
            started,
            error_type,
        )

        return False
