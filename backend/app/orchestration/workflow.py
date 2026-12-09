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
from app.business_logic.escalation_rules import error_decision, evaluate_escalation
from app.business_logic.recommendation_engine import recommend
from app.guardrails.guardrail_manager import GuardrailManager
from app.knowledge.analysis_retrieval import build_analysis_context
from app.knowledge.rag_pipeline import run_rag
from app.observability.metrics import record_human_review
from app.observability.tracing import trace_workflow
from app.orchestration.execution_context import ExecutionContext
from app.orchestration.state import WorkflowState
from app.orchestration.verified_evaluation import apply_verified_evaluation
from app.orchestration.research_query import build_research_query
from app.business_logic.compliance_rules import load_rules
from app.business_logic.risk_rules import load_risk_rules
from app.rule_governance.service import RuleGovernanceService

logger = logging.getLogger(__name__)


@dataclass
class WorkflowDeps:
    """Everything a workflow calls. Tests replace these with fakes.
    Agents only need a `name` and an async `run(input)` returning an AgentResult."""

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
    rag: Callable[[str, str], Awaitable[Any]] = run_rag
    analysis_context: Callable[[str], Awaitable[Any]] = build_analysis_context
    include_analysis_research: bool = True
    load_compliance_rules: Callable[[], Any] = load_rules
    load_risk_rules: Callable[[], Any] = load_risk_rules
    rule_governance: RuleGovernanceService | None = None


async def _run_agent(state: WorkflowState, agent: Any, build_input: Callable[[], Any], *, fatal: bool = True):
    """Run one agent, record the step, and return its output (None on failure)."""
    started = time.perf_counter()

    try:
        result = await agent.run(build_input())
    except Exception as exc:
        logger.error(
            "Workflow step %s raised %s",
            agent.name,
            type(exc).__name__,
        )

        result = AgentResult(
            agent=agent.name,
            status="failed",
            output=None,
            error_type=type(exc).__name__,
            duration_ms=int(
                (time.perf_counter() - started) * 1000
            ),
            usage=AgentUsage(),
        )

    state.record_step(result, fatal=fatal)

    return result.output if result.status == "ok" else None


async def _run_parallel_agents(
    state: WorkflowState,
    jobs: list[tuple[str, Any, Callable[[], Any], bool]],
) -> dict[str, Any | None]:
    """Run independent agents concurrently and record results in stable plan order.

    Each agent owns its execution/usage trace. Results are committed to workflow
    state only after all sibling tasks finish, so persisted step ordering remains
    deterministic even when completion ordering differs.
    """
    async def invoke(name: str, agent: Any, build_input: Callable[[], Any]):
        started = time.perf_counter()
        try:
            result = await agent.run(build_input())
            return result
        except Exception as exc:
            logger.error("Parallel workflow step %s raised %s", name, type(exc).__name__)
            return AgentResult(
                agent=name,
                status="failed",
                output=None,
                error_type=type(exc).__name__,
                duration_ms=int((time.perf_counter() - started) * 1000),
                usage=AgentUsage(),
            )

    results = await asyncio.gather(
        *(invoke(name, agent, build_input) for name, agent, build_input, _ in jobs)
    )
    outputs: dict[str, Any | None] = {}
    for (name, _agent, _build_input, fatal), result in zip(jobs, results):
        state.record_step(result, fatal=fatal)
        outputs[name] = result.output if result.status == "ok" else None
    return outputs


async def _retrieve(state: WorkflowState, call: Callable[[], Awaitable[Any]]):
    try:
        return await call()
    except Exception as exc:
        logger.error("Workflow retrieval raised %s", type(exc).__name__)
        state.record_error("retrieval", type(exc).__name__)
        return None


def _note_retrieval(state: WorkflowState, context: Any) -> None:
    """Record retrieval guardrail findings, and tell the user when passages were withheld."""
    findings = list(context.guardrail_findings)
    if not findings:
        return
    state.guardrail_findings.extend(findings)
    withheld = sum(1 for f in findings if f.action == "block")
    if withheld:
        state.warnings.append(f"{withheld} retrieved passage(s) were withheld as suspicious and not used")


def _note_research(state: WorkflowState, research: Any) -> None:
    """Record knowledge-retrieval findings, and tell the user when passages were withheld."""
    state.guardrail_findings.extend(research.findings)
    if research.withheld_count:
        state.warnings.append(f"{research.withheld_count} knowledge passage(s) were withheld as suspicious and not used")


def _reader_facing_warnings(warnings: list[str]) -> list[str]:
    """Translate relevant workflow warnings into plain-language report notes."""
    messages: list[str] = []

    for warning in warnings:
        text = warning.casefold()

        if "recommendations could not be generated" in text:
            message = (
                "Recommendations could not be generated for this document."
            )
        elif "withheld as suspicious" in text:
            message = (
                "Some document or reference passages were excluded because "
                "they were flagged as suspicious. The analysis does not rely "
                "on those passages."
            )
        elif "step failed" in text and "results are missing" in text:
            message = (
                "Some analysis results could not be completed and are not "
                "included in this report."
            )
        else:
            # Internal guardrail and processing diagnostics stay internal.
            continue

        if message not in messages:
            messages.append(message)

    return messages


def _with_warnings(summary: SummaryReport, warnings: list[str]) -> SummaryReport:
    """Add skipped-step warnings to the report so a missing section can never go unnoticed."""
    if not warnings:
        return summary
    status = summary.status if summary.status == "unverified" else "ok_with_gaps"
    updated = summary.model_copy(
        update={"could_not_confirm": [*summary.could_not_confirm, *warnings], "status": status}
    )
    return updated.model_copy(update={"markdown": render_markdown(updated)})


def _withhold_outputs(state: WorkflowState) -> None:
    """Drop every model-written output. contract and verification (verified, deterministic data) stay."""
    state.legal_answer = None
    state.document_answer = None
    state.summary = None
    state.compliance = None
    state.risk = None


def _sanitize(state: WorkflowState, deps: WorkflowDeps, which: str) -> None:
    """Screen model-written text in the compliance or risk report. Fails closed on any error."""
    report = getattr(state, which)
    if report is None:
        return
    try:
        screen = deps.guardrails.screen_compliance if which == "compliance" else deps.guardrails.screen_risk
        cleaned, findings = screen(report)
    except Exception as exc:
        logger.error("Guardrail %s screening raised %s", which, type(exc).__name__)
        state.record_error(f"guardrail:{which}", type(exc).__name__)
        _withhold_outputs(state)
        return

    setattr(state, which, cleaned)
    state.guardrail_findings.extend(findings)
    replaced = sum(1 for f in findings if f.code == "text_replaced")
    dropped = sum(1 for f in findings if f.code == "candidate_dropped")
    if replaced:
        state.warnings.append(
            f"{replaced} model-written explanation or action text(s) were replaced by an automated safety check"
        )
    if dropped:
        state.warnings.append(f"{dropped} suggested risk(s) were dropped by an automated safety check")


def _screen(state: WorkflowState, deps: WorkflowDeps, context: Any) -> None:
    """Output guardrail. Fails closed: a block or an error withholds every model-written output."""
    if state.status != "running":
        return
    try:
        result = deps.guardrails.check_outputs(state, context)
    except Exception as exc:
        logger.error("Output guardrail raised %s", type(exc).__name__)
        state.record_error("guardrail:output", type(exc).__name__)
        _withhold_outputs(state)
        return

    state.guardrail_findings.extend(result.findings)
    if result.action == "block":
        logger.warning("Output guardrail blocked %s: %s", state.workflow, sorted({f.code for f in result.findings}))
        state.fail("guardrail:output")
        _withhold_outputs(state)
    elif result.action == "flag":
        state.warnings.append(f"Output guardrail flagged {len(result.findings)} item(s) for review")


async def _legal_question(state: WorkflowState, deps: WorkflowDeps) -> None:
    question = state.question.strip()

    # Handle greetings before research/LLM work.
    # Handle greetings through the LLM, without unnecessary legal research.
    if question.casefold() in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening"}:
        greeting = await _run_agent(
            state,
            deps.legal,
            lambda: LegalQuestionInput(question=question, knowledge=None),
        )
        if greeting is not None:
            state.legal_answer = greeting
        _screen(state, deps, None)
        return

    research = await _run_agent(
        state, deps.research, lambda: ResearchInput(question=question)
    )
    if research is None:  # the research step failed: never answer from memory
        return

    state.research = research
    _note_research(state, research)

    if research.status == "unavailable":
        state.warnings.append(
            "Legal knowledge-base retrieval was unavailable. "
            "The response will use general LLM knowledge and has not been verified against LegalMind's sources."
        )

    state.legal_answer = await _run_agent(
        state,
        deps.legal,
        lambda: LegalQuestionInput(question=question, knowledge=research),
    )
    _screen(state, deps, None)


async def _document_qa(state: WorkflowState, deps: WorkflowDeps) -> None:
    doc, question = state.document_id, state.question
    rag = await _retrieve(state, lambda: deps.rag(question, doc))
    if rag is None:
        return
    _note_retrieval(state, rag.context)
    state.document_answer = await _run_agent(
        state,
        deps.qa,
        lambda: DocumentQuestionInput(document_id=doc, question=question, context=rag.context),
    )
    _screen(state, deps, rag.context)


async def _full_analysis(state: WorkflowState, deps: WorkflowDeps) -> None:
    doc = state.document_id
    context = await _retrieve(state, lambda: deps.analysis_context(doc))
    if context is None:
        return
    _note_retrieval(state, context)
    if not context.evidence:
        state.record_error("retrieval", "NoEvidence")
        return
    # Load one validated rule configuration for the entire analysis.
    try:
        if deps.rule_governance is not None:
            if not state.jurisdiction or not state.contract_type:
                raise ValueError(
                    "Jurisdiction and contract type are required for governed analysis"
                )

            compliance_set, risk_set = await asyncio.gather(
                deps.rule_governance.load_compliance_rules(
                    jurisdiction=state.jurisdiction,
                    contract_type=state.contract_type,
                ),
                deps.rule_governance.load_risk_rules(
                    jurisdiction=state.jurisdiction,
                    contract_type=state.contract_type,
                ),
            )

            compliance_rules = compliance_set.rules
            risk_rules = risk_set.rules

            state.rule_provenance = {
                "compliance": compliance_set.entry.model_dump(mode="json"),
                "risk": risk_set.entry.model_dump(mode="json"),
            }

        else:
            from app.config import get_settings

            if get_settings().app_env.strip().lower() not in {
                "development", "testing", "test"
            }:
                raise RuntimeError(
                    "Governed rule loading is required outside development/testing"
                )

            compliance_rules = deps.load_compliance_rules()
            risk_rules = deps.load_risk_rules()

        if not compliance_rules:
            raise ValueError("No compliance rules configured")

        if not risk_rules:
            raise ValueError("No risk rules configured")

    except Exception as exc:
        logger.exception("Workflow rule configuration could not be loaded")
        state.record_error("rule_configuration", type(exc).__name__)
        return

    contract = await _run_agent(
        state, deps.contract, lambda: ContractAnalysisInput(document_id=doc, context=context)
    )
    if contract is None:
        return
    state.contract = contract

    parallel_jobs: list[tuple[str, Any, Callable[[], Any], bool]] = []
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

    parallel_outputs = await _run_parallel_agents(state, parallel_jobs)

    research = parallel_outputs.get("research")
    if research is not None:
        state.research = research
        _note_research(state, research)
        if research.status == "unavailable":
            state.warnings.append(
                "Legal reference research was unavailable; "
                "the report is based on the uploaded document "
                "and configured checks."
            )
        elif research.status == "not_found":
            state.warnings.append(
                "No relevant registered legal reference passages "
                "were retrieved. The report relies on document "
                "evidence and configured checks."
            )

        if research.truncated:
            state.warnings.append(
                "Legal reference research was limited by the "
                "configured context budget."
            )

    state.compliance = parallel_outputs.get("compliance")
    _sanitize(state, deps, "compliance")
    if state.status == "failed":
        return

    state.risk = parallel_outputs.get("risk")
    _sanitize(state, deps, "risk")
    if state.status == "failed":
        return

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

    if not apply_verified_evaluation(
        state,
        compliance_rules=compliance_rules,
        risk_rules=risk_rules,
    ):
        return

    verification = state.verification

    summary = await _run_agent(
        state,
        deps.summary,
        lambda: SummaryInput(
            document_id=doc, context=context, analysis=contract, verification=verification,
            compliance=state.compliance, risk=state.risk,
            include_overview=False,
        ),
    )
    if summary is None:
        return
    state.summary = _with_warnings(summary, state.warnings)
    _screen(state, deps, context)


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


async def run_workflow(state: WorkflowState, deps: WorkflowDeps | None = None) -> WorkflowState:
    if deps is None:
        deps = WorkflowDeps()
    ctx = ExecutionContext.begin(state.request_id, state.workflow)
    async with trace_workflow(
        state.workflow,
        request_id=state.request_id,
        document_id=state.document_id,
    ) as span:
        try:
            await _RUNNERS[state.workflow](state, deps)
        except Exception as exc:  # a workflow bug must never leave the state "running"
            logger.error("Workflow %s crashed: %s", state.workflow, type(exc).__name__)
            state.record_error("workflow", type(exc).__name__)

        try:
            decision = deps.escalate(state)
        except Exception as exc:  # fail closed: a broken check must never read as "no review needed"
            logger.error("Escalation raised %s", type(exc).__name__)
            decision = error_decision()
        state.needs_human_review = decision.needs_human_review
        state.review_codes = decision.codes
        state.review_reasons = decision.reasons

        if state.needs_human_review:
            record_human_review(decision="escalated")

        try:
            state.recommendations = deps.recommender(state)
        except Exception as exc:  # advice text only: a failure is a warning, never a failed job
            logger.error("Recommendation engine raised %s", type(exc).__name__)
            state.recommendations = []
            state.warnings.append("Recommendations could not be generated")

        state.duration_ms = ctx.elapsed_ms
        state.complete()
        span.set_attribute("workflow.status", state.status)
        span.set_attribute("workflow.steps", len(state.steps))
        span.set_attribute("workflow.total_tokens", state.total_tokens)
        span.set_attribute("workflow.needs_human_review", state.needs_human_review)

    logger.info(
        "Workflow %s id=%s status=%s steps=%d llm_calls=%d tokens=%d duration_ms=%d",
        state.workflow, state.request_id, state.status, len(state.steps),
        state.total_llm_calls, state.total_tokens, state.duration_ms,
    )
    return state