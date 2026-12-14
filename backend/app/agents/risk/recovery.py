"""One bounded recovery pass for missing configured risk facts.

Never replaces original findings, reuses original evidence identities,
and never authorizes claims. The normal semantic verifier runs afterwards.
"""
from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field

from app.agents.base_agent import BaseAgent
from app.agents.contract.agent import _ground
from app.agents.contract.prompts import build_messages
from app.agents.contract.schemas import (
    ContractAnalysis, ContractExtraction, ContractFactsExtraction,
)
from app.config import get_settings
from app.knowledge.retriever import retrieve_many
from app.llm.token_manager import get_tracker
from app.schemas.document import BuiltContext, EvidenceItem
from app.schemas.risk import RiskRule

logger = logging.getLogger(__name__)
MAX_CONTEXT_CHARS = 6000
MAX_OUTPUT_TOKENS = 1000
# Leave capacity for mandatory semantic verification. Actual provider
# reservations are still enforced by the existing token manager.
MIN_REMAINING_TOKENS = 16000
MAX_TOP_K = 6
ALTERNATE_QUERIES = {
    "payment_terms": "invoice due date payment deadline net days fees instalments payment schedule",
    "termination_notice": "termination for convenience prior written notice notice period cancellation",
    "non_renewal_notice": "renewal expiry automatic extension opt out non renewal notice fixed term",
    "term_or_expiry": "initial term commencement expiration duration end date fixed term",
    "governing_law": "governed by construed in accordance with laws applicable jurisdiction",
    "effective_date": "agreement commencement effective date begins on",
    "breach_cure_period": "material breach remedy cure period days after written notice",
}


class RecoveryInput(BaseModel):
    document_id: str
    analysis: ContractAnalysis
    context: BuiltContext
    fields: list[str] = Field(min_length=1, max_length=7)


class RecoveryOutput(BaseModel):
    analysis: ContractAnalysis
    context: BuiltContext
    recovered_fields: list[str] = Field(default_factory=list)


def recovery_fields(analysis: ContractAnalysis, rules: list[RiskRule]) -> list[str]:
    if not get_settings().risk_fact_recovery_enabled:
        return []
    if analysis.completeness is None or not analysis.stage_completed("facts"):
        return []
    tracker = get_tracker()
    if tracker is not None and tracker.remaining_tokens < MIN_REMAINING_TOKENS:
        return []
    # Only missing facts; never overwrite an ambiguous/conflicting value.
    fields = dict.fromkeys(rule.field for rule in rules if rule.field in ALTERNATE_QUERIES)
    return [field for field in fields if getattr(analysis, field) is None]


def _render(evidence: list[EvidenceItem]) -> str:
    if not evidence:
        return ""
    return "<evidence>\n" + "\n\n".join(
        f"[{item.label}] (page {item.page_number})\n{item.text}" for item in evidence
    ) + "\n</evidence>"


def _select_context(original: BuiltContext, results, document_id: str) -> BuiltContext:
    existing = {}
    labels = set()
    for item in original.evidence:
        if item.document_id != document_id or item.chunk_index in existing:
            raise ValueError("Invalid original evidence identity")
        if not re.fullmatch(r"E[1-9]\d*", item.label) or item.label in labels:
            raise ValueError("Invalid original evidence label")
        existing[item.chunk_index] = item
        labels.add(item.label)
    next_label = max((int(label[1:]) for label in labels), default=0) + 1
    selected = {}
    findings = {}
    truncated = False
    for result in results:
        for finding in result.guardrail_findings:
            findings[(finding.guardrail, finding.code, finding.field, finding.action)] = finding
    # Round robin across fields, not score-only ranking across queries.
    for rank in range(max((len(result.chunks) for result in results), default=0)):
        for result in results:
            if rank >= len(result.chunks):
                continue
            chunk = result.chunks[rank]
            if chunk.document_id != document_id:
                raise ValueError("Recovery document mismatch")
            previous = existing.get(chunk.chunk_index) or selected.get(chunk.chunk_index)
            if previous is not None and (previous.text != chunk.text or previous.page_number != chunk.page_number):
                raise ValueError("Conflicting recovery evidence identity")
            if chunk.chunk_index in selected:
                continue
            item = previous or EvidenceItem(
                label=f"E{next_label}", document_id=document_id,
                chunk_index=chunk.chunk_index, page_number=chunk.page_number,
                text=chunk.text, score=chunk.score,
            )
            if len(_render([*selected.values(), item])) > MAX_CONTEXT_CHARS:
                truncated = True
                continue
            selected[chunk.chunk_index] = item
            if previous is None:
                next_label += 1
    evidence = list(selected.values())
    return BuiltContext(text=_render(evidence), evidence=evidence,
                        truncated=truncated, guardrail_findings=list(findings.values()))


class RiskFactRecoveryAgent(BaseAgent[RecoveryInput, RecoveryOutput]):
    name = "risk_fact_recovery"
    description = "Bounded targeted retrieval and grounding of missing risk facts"
    input_schema = RecoveryInput
    output_schema = RecoveryOutput

    async def execute(self, data: RecoveryInput) -> RecoveryOutput:
        if data.document_id != data.analysis.document_id:
            raise ValueError("Risk recovery document mismatch")
        if set(data.analysis.evidence_labels) != {e.label for e in data.context.evidence}:
            raise ValueError("Risk recovery context mismatch")
        if data.analysis.completeness is None or not data.analysis.stage_completed("facts"):
            raise ValueError("Recovery requires completed original facts stage")
        if any(field not in ALTERNATE_QUERIES or getattr(data.analysis, field) is not None for field in data.fields):
            raise ValueError("Invalid recovery field")
        fields = list(dict.fromkeys(data.fields))
        # Only static application-owned queries are cached. No contract text
        # or user question enters the static embedding cache.
        queries = [ALTERNATE_QUERIES[field] for field in fields]
        results = await retrieve_many(queries, data.document_id,
                                      top_k=MAX_TOP_K, concurrency=4,
                                      cache_static_queries=True)
        if len(results) != len(queries):
            raise RuntimeError("Risk recovery query count mismatch")
        target = _select_context(data.context, results, data.document_id)
        original = data.context.model_copy(update={
            "guardrail_findings": [*data.context.guardrail_findings, *target.guardrail_findings],
        })
        if not target.evidence:
            return RecoveryOutput(analysis=data.analysis, context=original)
        messages = build_messages(target.text, None, section="facts")
        messages[0]["content"] += (
            "\nExtract ONLY these missing fields: " + ", ".join(fields) +
            ". Return null for every other field, empty parties, and null for uncertain facts. "
            "Do not infer absence or applicability. Preserve conditions and exact evidence."
        )
        draft = await self.ask_structured(messages, ContractFactsExtraction,
                                          max_tokens=MAX_OUTPUT_TOKENS, max_attempts=1)
        proposed = {field: getattr(draft, field) for field in fields if getattr(draft, field) is not None}
        grounded, dropped = _ground(ContractExtraction.model_validate(proposed), target)
        accepted = {field: getattr(grounded, field) for field in fields if getattr(grounded, field) is not None}
        if not accepted:
            logger.info("Risk recovery unresolved: requested=%d rejected=%d", len(fields), dropped)
            return RecoveryOutput(analysis=data.analysis, context=original)
        # Only attach newly retrieved chunks actually cited by accepted facts.
        used = {ref.label for fact in accepted.values() for ref in fact.evidence}
        old_labels = {item.label for item in original.evidence}
        appended = [item for item in target.evidence if item.label in used and item.label not in old_labels]
        evidence = [*original.evidence, *appended]
        merged_context = BuiltContext(text=_render(evidence), evidence=evidence,
            truncated=original.truncated, guardrail_findings=original.guardrail_findings)
        # Preserve original extraction stage status and update evidence count.
        # This is supplemental evidence, not a declaration of full coverage.
        payload = data.analysis.model_dump()
        payload.update(accepted)
        payload["evidence_labels"] = [item.label for item in evidence]
        payload["completeness"]["evidence_count"] = len(evidence)
        merged = ContractAnalysis.model_validate(payload)
        logger.info("Risk recovery completed: requested=%d recovered=%d new_chunks=%d rejected=%d",
                    len(fields), len(accepted), len(appended), dropped)
        return RecoveryOutput(analysis=merged, context=merged_context,
                              recovered_fields=list(accepted))
