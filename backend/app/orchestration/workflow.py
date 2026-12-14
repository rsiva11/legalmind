
"""Concurrent, evidence-grounded legal workflow orchestration."""

from __future__ import annotations

import asyncio
import logging
import time

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.agents.base_agent import AgentResult, AgentUsage
from app.agents.compliance.agent import ComplianceAgent
from app.agents.compliance.schemas import ComplianceInput
from app.agents.contract.agent import ContractAgent
from app.agents.contract.schemas import ContractAnalysisInput
from app.agents.document_qa.agent import DocumentQAAgent
from app.agents.document_qa.schemas import DocumentQuestionInput
from app.agents.legal_assistant.agent import LegalAssistantAgent
from app.agents.legal_assistant.schemas import LegalQuestionInput
from app.agents.research.agent import ResearchAgent
from app.agents.research.schemas import ResearchInput
from app.agents.risk.agent import RiskAgent
from app.agents.risk.schemas import RiskInput
from app.agents.summary.agent import SummaryAgent, render_markdown
from app.agents.summary.schemas import SummaryInput, SummaryReport
from app.agents.verification.agent import VerificationAgent
from app.agents.verification.schemas import VerificationInput
from app.business_logic.compliance_rules import load_rules
from app.business_logic.risk_rules import load_risk_rules
from app.agents.risk.recovery import RiskFactRecoveryAgent, RecoveryInput, recovery_fields
from app.business_logic.escalation_rules import (
    error_decision,
    evaluate_escalation,
)
from app.business_logic.recommendation_engine import recommend
from app.config import get_settings
from app.guardrails.guardrail_manager import GuardrailManager
from app.knowledge.analysis_retrieval import build_analysis_context
from app.knowledge.rag_pipeline import run_rag
from app.observability.metrics import record_human_review
from app.observability.tracing import (
    trace_async_span,
    trace_workflow,
)
from app.orchestration.execution_context import ExecutionContext
from app.orchestration.research_query import build_research_query
from app.orchestration.state import WorkflowState
from app.orchestration.analysis_progress import AnalysisProgress, track_stage
from app.orchestration.verified_evaluation import (
    apply_verified_evaluation,
)
from app.rule_governance.service import RuleGovernanceService


logger = logging.getLogger(__name__)


DEVELOPMENT_ENVIRONMENTS = frozenset({
    "development",
    "testing",
    "test",
})


GREETINGS = frozenset({
    "hi",
    "hello",
    "hey",
    "good morning",
    "good afternoon",
    "good evening",
})


@dataclass
class WorkflowDeps:
    """Injectable workflow dependencies."""

    legal: Any = field(default_factory=LegalAssistantAgent)
    research: Any = field(default_factory=ResearchAgent)
    qa: Any = field(default_factory=DocumentQAAgent)
    contract: Any = field(default_factory=ContractAgent)
    compliance: Any = field(default_factory=ComplianceAgent)
    risk: Any = field(default_factory=RiskAgent)
    verification: Any = field(default_factory=VerificationAgent)
    summary: Any = field(default_factory=SummaryAgent)
    guardrails: Any = field(default_factory=GuardrailManager)

    escalate: Callable[[Any], Any] = evaluate_escalation
    recommender: Callable[[Any], Any] = recommend

    rag: Callable[
        [str, str],
        Awaitable[Any],
    ] = run_rag

    analysis_context: Callable[
        [str],
        Awaitable[Any],
    ] = build_analysis_context

    include_analysis_research: bool = True

    load_compliance_rules: Callable[[], Any] = load_rules
    load_risk_rules: Callable[[], Any] = load_risk_rules

    rule_governance: RuleGovernanceService | None = None


@dataclass(frozen=True, slots=True)
class AnalysisRules:
    """Validated rules shared across the analysis workflow."""

    compliance: Any
    risk: Any
    provenance: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class PreparationResult:
    """Independent preparation operation result."""

    component: str

    output: Any = None

    duration_ms: int = 0

    error_type: str | None = None

    @property
    def successful(self) -> bool:
        return (
            self.error_type is None
            and self.output is not None
        )


@dataclass(frozen=True, slots=True)
class AnalysisPreparation:
    """Document evidence and validated rule configuration."""

    context: Any
    rules: AnalysisRules


def _elapsed_ms(started: float) -> int:

    return max(
        0,
        int(
            (time.perf_counter() - started) * 1000
        ),
    )


async def _invoke_agent(
    agent: Any,
    build_input: Callable[[], Any],
    *,
    name: str | None = None,
) -> AgentResult:
    """Execute an agent without mutating shared workflow state."""

    started = time.perf_counter()

    agent_name = name or agent.name

    try:

        return await agent.run(
            build_input()
        )

    except asyncio.CancelledError:
        raise

    except Exception as exc:

        logger.error(
            "Workflow agent failed: "
            "agent=%s error_type=%s",
            agent_name,
            type(exc).__name__,
        )

        return AgentResult(
            agent=agent_name,
            status="failed",
            output=None,
            error_type=type(exc).__name__,
            duration_ms=_elapsed_ms(started),
            usage=AgentUsage(),
        )


async def _invoke_tracked_agent(
    state: WorkflowState,
    agent: Any,
    build_input: Callable[[], Any],
    *,
    name: str | None = None,
) -> AgentResult:
    """Record live status without changing agent outcomes or execution order."""
    with track_stage(state, name or agent.name) as stage:
        result = await _invoke_agent(agent, build_input, name=name)
        if stage is not None and result.status != "ok":
            stage.status = "failed"
        return result


async def _run_agent(
    state: WorkflowState,
    agent: Any,
    build_input: Callable[[], Any],
    *,
    fatal: bool = True,
):
    """Run and record one workflow agent."""

    result = await _invoke_tracked_agent(
        state,
        agent,
        build_input,
    )

    state.record_step(
        result,
        fatal=fatal,
    )

    return (
        result.output
        if result.status == "ok"
        else None
    )


async def _run_parallel_agents(
    state: WorkflowState,
    jobs: list[
        tuple[
            str,
            Any,
            Callable[[], Any],
            bool,
        ]
    ],
) -> dict[str, Any | None]:
    """Run independent agents concurrently.

    Results are committed in stable execution-plan order.
    Concurrent tasks never mutate workflow state directly.
    """

    if not jobs:
        return {}

    names = [
        name
        for name, _, _, _ in jobs
    ]

    if len(names) != len(set(names)):

        raise ValueError(
            "Duplicate parallel agent identities"
        )

    started = time.perf_counter()

    async with asyncio.TaskGroup() as group:

        tasks = [
            group.create_task(
                _invoke_tracked_agent(
                    state,
                    agent,
                    build_input,
                    name=name,
                ),
                name=f"agent:{name}",
            )
            for name, agent, build_input, _ in jobs
        ]

    outputs: dict[str, Any | None] = {}

    for (
        name,
        _agent,
        _build_input,
        fatal,
    ), task in zip(jobs, tasks):

        result = task.result()

        state.record_step(
            result,
            fatal=fatal,
        )

        outputs[name] = (
            result.output
            if result.status == "ok"
            else None
        )

    logger.info(
        "Parallel agents completed: "
        "agents=%d duration_ms=%d",
        len(jobs),
        _elapsed_ms(started),
    )

    return outputs


async def _retrieve(
    state: WorkflowState,
    call: Callable[[], Awaitable[Any]],
):
    """Execute a retrieval operation with failure handling."""

    started = time.perf_counter()

    try:

        async with trace_async_span(
            "workflow.retrieval",
            attributes={
                "request.id": state.request_id,
                "workflow.name": state.workflow,
            },
        ):

            result = await call()

        logger.info(
            "Workflow retrieval completed: "
            "workflow=%s duration_ms=%d",
            state.workflow,
            _elapsed_ms(started),
        )

        return result

    except asyncio.CancelledError:
        raise

    except Exception as exc:

        logger.error(
            "Workflow retrieval failed: "
            "error_type=%s duration_ms=%d",
            type(exc).__name__,
            _elapsed_ms(started),
        )

        state.record_error(
            "retrieval",
            type(exc).__name__,
        )

        return None


async def _load_analysis_rules(
    state: WorkflowState,
    deps: WorkflowDeps,
) -> AnalysisRules:
    """Load one validated rule configuration per analysis.

    Production workflows always require governed rules.
    Legacy loading remains restricted to development
    and testing environments.
    """

    governance = deps.rule_governance

    if governance is not None:

        if (
            not state.jurisdiction
            or not state.contract_type
        ):

            raise ValueError(
                "Jurisdiction and contract type "
                "are required for governed analysis"
            )

        async with asyncio.TaskGroup() as group:

            compliance_task = group.create_task(
                governance.load_compliance_rules(
                    jurisdiction=state.jurisdiction,
                    contract_type=state.contract_type,
                ),
                name="rules:compliance",
            )

            risk_task = group.create_task(
                governance.load_risk_rules(
                    jurisdiction=state.jurisdiction,
                    contract_type=state.contract_type,
                ),
                name="rules:risk",
            )

        compliance_set = compliance_task.result()

        risk_set = risk_task.result()

        compliance_rules = compliance_set.rules

        risk_rules = risk_set.rules

        provenance = {
            "compliance": (
                compliance_set.entry.model_dump(
                    mode="json"
                )
            ),
            "risk": (
                risk_set.entry.model_dump(
                    mode="json"
                )
            ),
        }

    else:

        environment = (
            get_settings()
            .app_env
            .strip()
            .lower()
        )

        if environment not in DEVELOPMENT_ENVIRONMENTS:

            raise RuntimeError(
                "Governed rule loading is required "
                "outside development/testing"
            )

        # Legacy loaders perform synchronous file
        # operations. Keep them off the event loop.
        async with asyncio.TaskGroup() as group:

            compliance_task = group.create_task(
                asyncio.to_thread(
                    deps.load_compliance_rules
                ),
                name="legacy-rules:compliance",
            )

            risk_task = group.create_task(
                asyncio.to_thread(
                    deps.load_risk_rules
                ),
                name="legacy-rules:risk",
            )

        compliance_rules = compliance_task.result()

        risk_rules = risk_task.result()

        provenance = None

    if not compliance_rules:

        raise ValueError(
            "No compliance rules configured"
        )

    if not risk_rules:

        raise ValueError(
            "No risk rules configured"
        )

    return AnalysisRules(
        compliance=compliance_rules,
        risk=risk_rules,
        provenance=provenance,
    )


async def _run_preparation_operation(
    *,
    state: WorkflowState,
    component: str,
    operation: Callable[[], Awaitable[Any]],
) -> PreparationResult:
    """Execute preparation without shared state mutation."""

    started = time.perf_counter()

    try:

        async with trace_async_span(
            f"workflow.prepare.{component}",
            attributes={
                "request.id": state.request_id,
                "workflow.name": state.workflow,
            },
        ) as span:

            output = await operation()

            if output is None:

                raise RuntimeError(
                    "Preparation returned no result"
                )

            duration_ms = _elapsed_ms(started)

            span.set_attribute(
                "workflow.preparation.duration_ms",
                duration_ms,
            )

        return PreparationResult(
            component=component,
            output=output,
            duration_ms=duration_ms,
        )

    except asyncio.CancelledError:
        raise

    except Exception as exc:

        duration_ms = _elapsed_ms(started)

        logger.error(
            "Analysis preparation failed: "
            "component=%s error_type=%s duration_ms=%d",
            component,
            type(exc).__name__,
            duration_ms,
        )

        return PreparationResult(
            component=component,
            duration_ms=duration_ms,
            error_type=type(exc).__name__,
        )


async def _prepare_full_analysis(
    state: WorkflowState,
    deps: WorkflowDeps,
) -> AnalysisPreparation | None:
    """Retrieve evidence and load governed rules concurrently.

    Extraction starts only after both preparation
    operations have completed successfully.
    """

    doc = state.document_id

    if not doc:

        state.record_error(
            "retrieval",
            "MissingDocumentId",
        )

        return None

    started = time.perf_counter()

    async with trace_async_span(
        "workflow.analysis_preparation",
        attributes={
            "request.id": state.request_id,
            "workflow.name": state.workflow,
        },
    ) as span:

        async with asyncio.TaskGroup() as group:

            retrieval_task = group.create_task(
                _run_preparation_operation(
                    state=state,
                    component="retrieval",
                    operation=lambda: (
                        deps.analysis_context(doc)
                    ),
                ),
                name="analysis:retrieval",
            )

            rules_task = group.create_task(
                _run_preparation_operation(
                    state=state,
                    component="rule_configuration",
                    operation=lambda: (
                        _load_analysis_rules(
                            state,
                            deps,
                        )
                    ),
                ),
                name="analysis:rule_configuration",
            )

        retrieval_result = retrieval_task.result()

        rules_result = rules_task.result()

        duration_ms = _elapsed_ms(started)

        span.set_attribute(
            "workflow.preparation.retrieval_ms",
            retrieval_result.duration_ms,
        )

        span.set_attribute(
            "workflow.preparation.rules_ms",
            rules_result.duration_ms,
        )

        span.set_attribute(
            "workflow.preparation.total_ms",
            duration_ms,
        )

    logger.info(
        "Analysis preparation completed: "
        "retrieval_ms=%d rules_ms=%d "
        "parallel_duration_ms=%d "
        "retrieval_success=%s rules_success=%s",
        retrieval_result.duration_ms,
        rules_result.duration_ms,
        duration_ms,
        retrieval_result.successful,
        rules_result.successful,
    )

    # Preserve the original failure precedence:
    # evidence retrieval is evaluated first.
    if not retrieval_result.successful:

        state.record_error(
            "retrieval",
            retrieval_result.error_type
            or "RetrievalUnavailable",
        )

        return None

    context = retrieval_result.output

    _note_retrieval(
        state,
        context,
    )

    if not context.evidence:

        state.record_error(
            "retrieval",
            "NoEvidence",
        )

        return None

    if not rules_result.successful:

        state.record_error(
            "rule_configuration",
            rules_result.error_type
            or "RuleConfigurationUnavailable",
        )

        return None

    rules = rules_result.output

    if not isinstance(rules, AnalysisRules):

        state.record_error(
            "rule_configuration",
            "InvalidRuleConfiguration",
        )

        return None

    state.rule_provenance = rules.provenance

    return AnalysisPreparation(
        context=context,
        rules=rules,
    )


def _note_retrieval(
    state: WorkflowState,
    context: Any,
) -> None:
    """Record document evidence guardrail findings."""

    findings = list(
        context.guardrail_findings
    )

    if not findings:
        return

    state.guardrail_findings.extend(
        findings
    )

    withheld = sum(
        finding.action == "block"
        for finding in findings
    )

    if withheld:

        state.warnings.append(
            f"{withheld} retrieved passage(s) "
            "were withheld as suspicious and not used"
        )


def _note_research(
    state: WorkflowState,
    research: Any,
) -> None:
    """Record legal knowledge retrieval findings."""

    state.guardrail_findings.extend(
        research.findings
    )

    if research.withheld_count:

        state.warnings.append(
            f"{research.withheld_count} knowledge "
            "passage(s) were withheld as suspicious "
            "and not used"
        )


def _reader_facing_warnings(
    warnings: list[str],
) -> list[str]:
    """Translate internal limitations into report notices."""

    messages: list[str] = []

    for warning in warnings:

        text = warning.casefold()

        if (
            "recommendations could not be generated"
            in text
        ):

            message = (
                "Recommendations could not be "
                "generated for this document."
            )

        elif "withheld as suspicious" in text:

            message = (
                "Some document or reference passages "
                "were excluded because they were "
                "flagged as suspicious. The analysis "
                "does not rely on those passages."
            )

        elif (
            "step failed" in text
            and "results are missing" in text
        ):

            message = (
                "Some analysis results could not "
                "be completed and are not included "
                "in this report."
            )

        else:
            continue

        if message not in messages:

            messages.append(message)

    return messages


def _with_warnings(
    summary: SummaryReport,
    warnings: list[str],
) -> SummaryReport:
    """Preserve missing-stage limitations in the summary."""

    if not warnings:
        return summary

    status = (
        summary.status
        if summary.status == "unverified"
        else "ok_with_gaps"
    )

    limitations = list(dict.fromkeys([
        *summary.could_not_confirm,
        *warnings,
    ]))

    updated = summary.model_copy(
        update={
            "could_not_confirm": limitations,
            "status": status,
        }
    )

    return updated.model_copy(
        update={
            "markdown": render_markdown(updated),
        }
    )


def _withhold_outputs(
    state: WorkflowState,
) -> None:
    """Withhold unsafe model-generated outputs."""

    state.legal_answer = None

    state.document_answer = None

    state.summary = None

    state.compliance = None

    state.risk = None


def _sanitize(
    state: WorkflowState,
    deps: WorkflowDeps,
    which: str,
) -> None:
    """Screen compliance and risk report text."""

    report = getattr(
        state,
        which,
    )

    if report is None:
        return

    try:

        screen = (
            deps.guardrails.screen_compliance
            if which == "compliance"
            else deps.guardrails.screen_risk
        )

        cleaned, findings = screen(
            report
        )

    except Exception as exc:

        logger.error(
            "Report screening failed: "
            "component=%s error_type=%s",
            which,
            type(exc).__name__,
        )

        state.record_error(
            f"guardrail:{which}",
            type(exc).__name__,
        )

        _withhold_outputs(state)

        return

    setattr(
        state,
        which,
        cleaned,
    )

    state.guardrail_findings.extend(
        findings
    )

    replaced = sum(
        finding.code == "text_replaced"
        for finding in findings
    )

    dropped = sum(
        finding.code == "candidate_dropped"
        for finding in findings
    )

    if replaced:

        state.warnings.append(
            f"{replaced} model-written explanation "
            "or action text(s) were replaced by "
            "an automated safety check"
        )

    if dropped:

        state.warnings.append(
            f"{dropped} suggested risk(s) were "
            "dropped by an automated safety check"
        )


def _screen(
    state: WorkflowState,
    deps: WorkflowDeps,
    context: Any,
) -> None:
    """Apply fail-closed output guardrails."""

    if state.status != "running":
        return

    try:

        result = deps.guardrails.check_outputs(
            state,
            context,
        )

    except Exception as exc:

        logger.error(
            "Output guardrail failed: error_type=%s",
            type(exc).__name__,
        )

        state.record_error(
            "guardrail:output",
            type(exc).__name__,
        )

        _withhold_outputs(state)

        return

    state.guardrail_findings.extend(
        result.findings
    )

    if result.action == "block":

        logger.warning(
            "Output guardrail blocked workflow=%s codes=%s",
            state.workflow,
            sorted({
                finding.code
                for finding in result.findings
            }),
        )

        state.fail(
            "guardrail:output"
        )

        _withhold_outputs(state)

    elif result.action == "flag":

        state.warnings.append(
            f"Output guardrail flagged "
            f"{len(result.findings)} item(s) for review"
        )


async def _legal_question(
    state: WorkflowState,
    deps: WorkflowDeps,
) -> None:
    """Execute a general legal question workflow."""

    question = (
        state.question or ""
    ).strip()

    if not question:

        state.record_error(
            "legal",
            "MissingQuestion",
        )

        return

    if question.casefold() in GREETINGS:

        greeting = await _run_agent(
            state,
            deps.legal,
            lambda: LegalQuestionInput(
                question=question,
                knowledge=None,
            ),
        )

        if greeting is not None:

            state.legal_answer = greeting

        _screen(
            state,
            deps,
            None,
        )

        return

    research = await _run_agent(
        state,
        deps.research,
        lambda: ResearchInput(
            question=question,
        ),
    )

    if research is None:
        return

    state.research = research

    _note_research(
        state,
        research,
    )

    if research.status == "unavailable":

        state.warnings.append(
            "Legal knowledge-base retrieval was "
            "unavailable. The response will use "
            "general LLM knowledge and has not "
            "been verified against LegalMind's sources."
        )

    state.legal_answer = await _run_agent(
        state,
        deps.legal,
        lambda: LegalQuestionInput(
            question=question,
            knowledge=research,
        ),
    )

    _screen(
        state,
        deps,
        None,
    )


async def _document_qa(
    state: WorkflowState,
    deps: WorkflowDeps,
) -> None:
    """Execute document-grounded question answering."""

    doc = state.document_id

    question = state.question

    rag = await _retrieve(
        state,
        lambda: deps.rag(
            question,
            doc,
        ),
    )

    if rag is None:
        return

    _note_retrieval(
        state,
        rag.context,
    )

    state.document_answer = await _run_agent(
        state,
        deps.qa,
        lambda: DocumentQuestionInput(
            document_id=doc,
            question=question,
            context=rag.context,
        ),
    )

    _screen(
        state,
        deps,
        rag.context,
    )


def _apply_research_result(
    state: WorkflowState,
    research: Any,
) -> None:
    """Apply optional legal reference research."""

    if research is None:
        return

    state.research = research

    _note_research(
        state,
        research,
    )

    if research.status == "unavailable":

        state.warnings.append(
            "Legal reference research was unavailable; "
            "the report is based on the uploaded "
            "document and configured checks."
        )

    elif research.status == "not_found":

        state.warnings.append(
            "No relevant registered legal reference "
            "passages were retrieved. The report relies "
            "on document evidence and configured checks."
        )

    if research.truncated:

        state.warnings.append(
            "Legal reference research was limited "
            "by the configured context budget."
        )


async def _full_analysis(
    state: WorkflowState,
    deps: WorkflowDeps,
) -> None:
    """Execute optimized full contractual analysis."""

    doc = state.document_id

    # Stage 1:
    # Retrieve evidence and load governed rules
    # concurrently, before any extraction LLM call.
    with track_stage(state, "preparation") as stage:
        preparation = await _prepare_full_analysis(state, deps)
        if stage is not None and preparation is None:
            stage.status = "failed"

    if preparation is None:
        return

    context = preparation.context

    compliance_rules = (
        preparation.rules.compliance
    )

    risk_rules = (
        preparation.rules.risk
    )

    # Stage 2:
    # Extract contractual facts, clauses and obligations.
    contract = await _run_agent(
        state,
        deps.contract,
        lambda: ContractAnalysisInput(
            document_id=doc,
            context=context,
        ),
    )

    if contract is None:
        return

    # Supplemental evidence is obtained before the mandatory verification.
    # Custom/injected test retrieval and contract agents remain isolated.
    if deps.analysis_context is build_analysis_context and isinstance(deps.contract, ContractAgent):
        fields = recovery_fields(contract, risk_rules)
        if fields:
            original_findings = len(context.guardrail_findings)
            recovery = await _run_agent(
                state, RiskFactRecoveryAgent(),
                lambda: RecoveryInput(document_id=doc, analysis=contract,
                                      context=context, fields=fields),
                fatal=False,
            )
            if recovery is not None:
                contract, context = recovery.analysis, recovery.context
                extra_findings = context.guardrail_findings[original_findings:]
                state.guardrail_findings.extend(extra_findings)
                if any(finding.action == "block" for finding in extra_findings):
                    state.warnings.append("Some supplemental evidence was withheld as suspicious and not used")

    state.contract = contract

    # Stage 3:
    # Independent research, compliance and risk.
    parallel_jobs: list[
        tuple[
            str,
            Any,
            Callable[[], Any],
            bool,
        ]
    ] = []

    if deps.include_analysis_research:

        parallel_jobs.append((
            "research",
            deps.research,
            lambda: ResearchInput(
                question=build_research_query(
                    contract,
                    jurisdiction=state.jurisdiction,
                    contract_type=state.contract_type,
                ),
                jurisdiction=state.jurisdiction,
            ),
            False,
        ))

    parallel_jobs.extend([
        (
            "compliance",
            deps.compliance,
            lambda: ComplianceInput(
                document_id=doc,
                analysis=contract,
                rules=compliance_rules,
            ),
            False,
        ),
        (
            "risk",
            deps.risk,
            lambda: RiskInput(
                document_id=doc,
                analysis=contract,
                context=context,
                rules=risk_rules,
            ),
            False,
        ),
    ])

    parallel_outputs = await _run_parallel_agents(
        state,
        parallel_jobs,
    )

    _apply_research_result(
        state,
        parallel_outputs.get("research"),
    )

    # Stage 4:
    # Screen generated assessment text.
    state.compliance = parallel_outputs.get(
        "compliance"
    )

    _sanitize(
        state,
        deps,
        "compliance",
    )

    if state.status == "failed":
        return

    state.risk = parallel_outputs.get(
        "risk"
    )

    _sanitize(
        state,
        deps,
        "risk",
    )

    if state.status == "failed":
        return

    # Stage 5:
    # Verify contractual claims and evidence.
    verification = await _run_agent(
        state,
        deps.verification,
        lambda: VerificationInput(
            document_id=doc,
            context=context,
            analysis=contract,
            compliance=state.compliance,
            risk=state.risk,
            compliance_rules=compliance_rules,
            risk_rules=risk_rules,
        ),
    )

    if verification is None:
        return

    state.verification = verification

    # Stage 6:
    # Recalculate governed outcomes using verified
    # contractual findings and original validated rules.
    with track_stage(state, "verified_evaluation") as stage:
        verified = apply_verified_evaluation(
            state,
            compliance_rules=compliance_rules,
            risk_rules=risk_rules,
        )
        if stage is not None and not verified:
            stage.status = "failed"

    if not verified:
        return

    verification = state.verification

    # Stage 7:
    # Deterministic summary generation.
    summary = await _run_agent(
        state,
        deps.summary,
        lambda: SummaryInput(
            document_id=doc,
            context=context,
            analysis=contract,
            verification=verification,
            compliance=state.compliance,
            risk=state.risk,
            include_overview=False,
            verified_rule_recomputation=True,
        ),
    )

    if summary is None:
        return

    state.summary = _with_warnings(
        summary,
        state.warnings,
    )

    # Stage 8:
    # Final fail-closed output screening.
    with track_stage(state, "final_screening") as stage:
        _screen(state, deps, context)
        if stage is not None and state.status == "failed":
            stage.status = "failed"


_RUNNERS = {
    "legal_question": _legal_question,
    "document_qa": _document_qa,
    "full_analysis": _full_analysis,
}


def _build_research_query(
    contract: Any,
    *,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
) -> str:
    """Backward-compatible research query entry point."""

    return build_research_query(
        contract,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
    )


async def run_workflow(
    state: WorkflowState,
    deps: WorkflowDeps | None = None,
) -> WorkflowState:
    """Execute a complete legal workflow.

    Request token tracking, guardrails, escalation,
    recommendations and telemetry remain authoritative.
    """

    if deps is None:

        deps = WorkflowDeps()

    if state.workflow == "full_analysis":
        state.analysis_progress = AnalysisProgress.create(
            include_research=deps.include_analysis_research,
        )

    ctx = ExecutionContext.begin(
        state.request_id,
        state.workflow,
    )

    async with trace_workflow(
        state.workflow,
        request_id=state.request_id,
        document_id=state.document_id,
    ) as span:

        try:

            await _RUNNERS[state.workflow](
                state,
                deps,
            )

        except asyncio.CancelledError:
            raise

        except Exception as exc:

            logger.error(
                "Workflow execution failed: "
                "workflow=%s error_type=%s",
                state.workflow,
                type(exc).__name__,
            )

            state.record_error(
                "workflow",
                type(exc).__name__,
            )

        # Fail closed if escalation cannot complete.
        try:

            decision = deps.escalate(
                state
            )

        except Exception as exc:

            logger.error(
                "Escalation failed: error_type=%s",
                type(exc).__name__,
            )

            decision = error_decision()

        state.needs_human_review = (
            decision.needs_human_review
        )

        state.review_codes = decision.codes

        state.review_reasons = decision.reasons

        if state.needs_human_review:

            try:

                record_human_review(
                    decision="escalated"
                )

            except Exception as exc:

                logger.warning(
                    "Review telemetry unavailable: "
                    "error_type=%s",
                    type(exc).__name__,
                )

        # Recommendation generation remains
        # non-fatal and does not change rule outcomes.
        try:

            state.recommendations = (
                deps.recommender(state)
            )

        except Exception as exc:

            logger.error(
                "Recommendation generation failed: "
                "error_type=%s",
                type(exc).__name__,
            )

            state.recommendations = []

            state.warnings.append(
                "Recommendations could not be generated"
            )

        state.duration_ms = ctx.elapsed_ms

        state.complete()

        span.set_attribute(
            "workflow.status",
            state.status,
        )

        span.set_attribute(
            "workflow.steps",
            len(state.steps),
        )

        span.set_attribute(
            "workflow.total_tokens",
            state.total_tokens,
        )

        span.set_attribute(
            "workflow.needs_human_review",
            state.needs_human_review,
        )

    logger.info(
        "Workflow completed: "
        "workflow=%s request_id=%s "
        "status=%s steps=%d llm_calls=%d "
        "tokens=%d duration_ms=%d",
        state.workflow,
        state.request_id,
        state.status,
        len(state.steps),
        state.total_llm_calls,
        state.total_tokens,
        state.duration_ms,
    )

    return state
