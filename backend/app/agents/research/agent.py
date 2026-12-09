
"""Guarded legal research with jurisdiction isolation."""

import logging
from pathlib import Path

from app.agents.base_agent import BaseAgent
from app.agents.research.schemas import (
    ResearchInput,
    ResearchResult,
)
from app.config import get_settings
from app.guardrails.guardrail_manager import GuardrailManager
from app.guardrails.result import GuardrailFinding
from app.knowledge.jurisdiction import jurisdiction_matches
from app.knowledge.knowledge_context import (
    build_context,
    fit_passages,
)
from app.knowledge.knowledge_manifest import (
    LoadedManifest,
    load_manifest,
)
from app.knowledge.knowledge_store import MongoKnowledgeBackend
from app.knowledge.knowledge_tools import (
    SEARCH_TOOL,
    build_tool_guardrail,
)
from app.schemas.knowledge import (
    KnowledgePassage,
    SourceRef,
)

logger = logging.getLogger(__name__)


class ResearchAgent(
    BaseAgent[ResearchInput, ResearchResult]
):
    name = "research"

    description = (
        "Searches registered legal sources through "
        "the tool guardrail with jurisdiction isolation"
    )

    input_schema = ResearchInput
    output_schema = ResearchResult

    def __init__(
        self,
        manifest: LoadedManifest | None = None,
        guardrails: GuardrailManager | None = None,
    ) -> None:
        self._manifest = manifest
        self._guardrails = guardrails

    def _resolve(
        self,
    ) -> tuple[LoadedManifest, GuardrailManager]:

        if self._manifest is None:
            self._manifest = load_manifest(
                Path(get_settings().knowledge_dir)
            )

        if self._guardrails is None:
            from app.knowledge.embedding_service import (
                embed_query,
            )

            tools = build_tool_guardrail(
                self._manifest,
                MongoKnowledgeBackend(),
                embed_query,
            )

            self._guardrails = GuardrailManager(
                tools=tools
            )

        return self._manifest, self._guardrails

    async def execute(
        self,
        data: ResearchInput,
    ) -> ResearchResult:

        settings = get_settings()
        manifest, guardrails = self._resolve()

        eligible_sources = {
            source.id: source
            for source in manifest.sources
            if jurisdiction_matches(
                data.jurisdiction,
                source.jurisdiction,
            )
        }

        if not eligible_sources:
            logger.warning(
                "Research unavailable: "
                "no registered sources for jurisdiction=%s",
                data.jurisdiction,
            )

            return ResearchResult(
                status="unavailable",
                unavailable_reason=(
                    "jurisdiction_not_supported"
                ),
            )

        session = guardrails.tool_session(
            self.name
        )

        call = await session.call(
            SEARCH_TOOL,
            {
                "query": data.question,
                "top_k": settings.knowledge_top_k,
            },
        )

        if call.status != "ok" or call.output is None:
            return ResearchResult(
                status="unavailable",
                unavailable_reason=(
                    call.record.code or call.status
                ),
                tool_calls=list(session.records),
                findings=list(session.findings),
            )

        passages: list[KnowledgePassage] = []

        local_dropped = 0
        jurisdiction_dropped = 0

        seen: set[tuple[str, int]] = set()

        for hit in call.output.hits:
            source = manifest.get(hit.source_id)

            if source is None:
                local_dropped += 1
                continue

            if source.id not in eligible_sources:
                jurisdiction_dropped += 1
                local_dropped += 1
                continue

            identity = (
                source.id,
                hit.chunk_index,
            )

            if identity in seen:
                local_dropped += 1
                continue

            seen.add(identity)

            passages.append(
                KnowledgePassage(
                    label=f"K{len(passages) + 1}",
                    source_id=source.id,
                    source_title=source.title,
                    source_url=source.source_url,
                    jurisdiction=source.jurisdiction,
                    version_note=source.version_note,
                    chunk_index=hit.chunk_index,
                    page_number=hit.page_number,
                    text=hit.text,
                    score=hit.score,
                )
            )

        kept, truncated = fit_passages(
            passages,
            settings.knowledge_context_max_chars,
        )

        sources: list[SourceRef] = []
        included_sources: set[str] = set()

        for passage in kept:
            if passage.source_id in included_sources:
                continue

            source = eligible_sources[
                passage.source_id
            ]

            included_sources.add(
                passage.source_id
            )

            sources.append(
                SourceRef(
                    source_id=source.id,
                    title=source.title,
                    publisher=source.publisher,
                    url=source.source_url,
                    jurisdiction=source.jurisdiction,
                    version_note=source.version_note,
                )
            )

        findings = list(session.findings)
        withheld = call.output.withheld

        if withheld:
            findings.append(
                GuardrailFinding(
                    guardrail="retrieval",
                    action="block",
                    code="suspicious_content",
                    field="knowledge",
                    detail=(
                        f"{withheld} knowledge passage(s) "
                        "were withheld from the model"
                    ),
                )
            )

        logger.info(
            "Research completed: "
            "jurisdiction=%s eligible_sources=%d "
            "passages=%d jurisdiction_dropped=%d "
            "withheld=%d truncated=%s",
            data.jurisdiction,
            len(eligible_sources),
            len(kept),
            jurisdiction_dropped,
            withheld,
            truncated,
        )

        return ResearchResult(
            status="found" if kept else "not_found",
            passages=kept,
            sources=sources,
            context=build_context(kept),
            truncated=truncated,
            withheld_count=withheld,
            dropped_count=(
                call.output.dropped + local_dropped
            ),
            tool_calls=list(session.records),
            findings=findings,
        )
