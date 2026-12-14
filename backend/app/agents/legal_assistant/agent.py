import logging
import re
from collections import Counter

from app.agents.base_agent import BaseAgent
from app.agents.legal_assistant.prompts import build_general_messages, build_messages
from app.agents.legal_assistant.schemas import (
    GeneralLegalDraft,
    LegalAnswer,
    LegalAnswerDraft,
    LegalQuestionInput,
)
from app.agents.research.schemas import ResearchResult
from app.schemas.knowledge import KnowledgeCitation
from app.utils.text_utils import norm, numbers_in

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "This is general legal information, not legal advice. "
    "For decisions about your own situation, consult a qualified lawyer."
)
GENERAL_DISCLAIMER = (
    "This is general legal information generated without verified statutory citations, not legal advice. "
    "For decisions about your own situation, consult a qualified lawyer."
)
NOT_FOUND_ANSWER = (
    "I could not find this in the legal knowledge base. "
    "It holds only a small set of Indian legal sources, so this does not mean there is no answer."
)
UNVERIFIED_ANSWER = (
    "I could not verify an answer against the legal knowledge base. "
    "Please consult a qualified lawyer or the official source."
)
RETRIEVAL_UNAVAILABLE_DISCLAIMER = (
    "LegalMind could not access its legal knowledge base for this response. "
    "This is general information generated without source verification and may be incomplete or outdated. "
    "It is not legal advice. Verify applicable law using current official sources and consult a qualified lawyer."
)

OUT_OF_SCOPE_ANSWER = (
    "I can help with legal questions about contracts, rights, obligations, "
    "consent, harassment, assault or abuse. Please clarify your legal question."
)

MAX_OUTPUT_TOKENS = 800
_LABEL = re.compile(r"\[(K\d+)\]")


def check_legal_answer(draft: LegalAnswerDraft, research: ResearchResult) -> LegalAnswer:
    """Code-only checks on the model's draft. Pure function, easy to test."""
    passages = {p.label: p for p in research.passages}
    common = {
        "evidence_labels": list(passages),
        "disclaimer": DISCLAIMER,
        "jurisdiction_dependent": draft.jurisdiction_dependent,
        "seek_professional_advice": draft.seek_professional_advice,
    }

    def fixed(status: str, text: str, reason: str | None = None) -> LegalAnswer:
        return LegalAnswer(status=status, answer=text, source="none", rejected_reason=reason, **common)

    if not draft.in_scope:
        return LegalAnswer(status="out_of_scope", in_scope=False, answer=OUT_OF_SCOPE_ANSWER, source="none", **common)
    if not draft.answered_from_knowledge:
        return fixed("not_found", NOT_FOUND_ANSWER)

    texts = [draft.answer, *draft.key_points]
    cited: list[str] = []
    for text in texts:
        for label in _LABEL.findall(text):
            if label not in cited:
                cited.append(label)

    unknown = [label for label in cited if label not in passages]
    if unknown:
        return fixed("unverified", UNVERIFIED_ANSWER, "cites unknown evidence: " + ", ".join(unknown))
    if not cited:
        return fixed("unverified", UNVERIFIED_ANSWER, "answer has no citations")

    good = []
    misses: Counter[str] = Counter()
    for q in draft.quotes:
        if q.label not in passages:
            misses["unknown label"] += 1
        elif q.label not in cited:
            misses["uncited label"] += 1
        elif norm(q.quote) not in norm(passages[q.label].text):
            misses["text not found"] += 1
        else:
            good.append(q)
    if not good:
        detail = ", ".join(
            f"{misses[k]} {k}" for k in ("unknown label", "uncited label", "text not found") if misses[k]
        )
        reason = f"no supporting quote could be verified ({len(draft.quotes)} quote(s)" + (f": {detail}" if detail else "") + ")"
        return fixed("unverified", UNVERIFIED_ANSWER, reason)

    cited_text = " ".join(passages[label].text for label in cited)
    missing = numbers_in(_LABEL.sub("", " ".join(texts))) - numbers_in(cited_text)
    if missing:
        return fixed(
            "unverified", UNVERIFIED_ANSWER,
            "number(s) not in the cited passages: " + ", ".join(f"{n:g}" for n in sorted(missing)),
        )

    citations = [
        KnowledgeCitation(
            label=label, source_id=passages[label].source_id, source_title=passages[label].source_title,
            source_url=passages[label].source_url, version_note=passages[label].version_note,
            page_number=passages[label].page_number, chunk_index=passages[label].chunk_index,
        )
        for label in cited
    ]
    return LegalAnswer(
        status="answered", answer=draft.answer, key_points=draft.key_points, quotes=good,
        citations=citations, source="knowledge_base", **common,
    )


class LegalAssistantAgent(BaseAgent[LegalQuestionInput, LegalAnswer]):
    name = "legal_assistant"
    description = "Answers general legal-information questions using only retrieved knowledge passages"
    input_schema = LegalQuestionInput
    output_schema = LegalAnswer

    async def execute(self, data: LegalQuestionInput) -> LegalAnswer:
        question = data.question.strip()

        # Greetings do not require legal knowledge retrieval or an LLM call.
        if question.casefold() in {
            "hi",
            "hello",
            "hey",
            "hi there",
            "hello there",
            "good morning",
            "good afternoon",
            "good evening",
        }:
            return LegalAnswer(
                status="answered",
                in_scope=True,
                answer="Hello! How can I help you with a legal question?",
                key_points=[],
                citations=[],
                jurisdiction_dependent=False,
                seek_professional_advice=False,
                source="none",
                disclaimer=DISCLAIMER,
            )

        knowledge = data.knowledge

        # Retrieval failed, but the LegalAssistant can still attempt a
        # general-information response with an explicit warning.
        if knowledge is not None and knowledge.status == "unavailable":
            answer = await self._answer_general(
                question,
                retrieval_unavailable=True,
            )
            logger.info(
                "Legal assistant status=%s source=%s retrieval=unavailable",
                answer.status,
                answer.source,
            )
            return answer

        # No relevant passages were found.
        if knowledge is None or not knowledge.passages:
            answer = await self._answer_general(question)
            logger.info(
                "Legal assistant status=%s source=%s",
                answer.status,
                answer.source,
            )
            return answer

        # Knowledge passages exist: retain the existing evidence validation.
        draft = await self.ask_structured(
            build_messages(question, knowledge.context),
            LegalAnswerDraft,
            max_tokens=MAX_OUTPUT_TOKENS,
        )

        answer = check_legal_answer(draft, knowledge)

        # The model explicitly reports that the passages do not answer.
        if answer.status == "not_found":
            answer = await self._answer_general(question)

        # Do not bypass the existing unverified-citation safeguards.
        logger.info(
            "Legal assistant status=%s source=%s",
            answer.status,
            answer.source,
        )
        return answer

    async def _answer_general(
        self,
        question: str,
        *,
        retrieval_unavailable: bool = False,
    ) -> LegalAnswer:
        draft = await self.ask_structured(
            build_general_messages(question),
            GeneralLegalDraft,
            max_tokens=MAX_OUTPUT_TOKENS,
        )

        if not draft.in_scope:
            return LegalAnswer(
                status="out_of_scope",
                in_scope=False,
                answer=OUT_OF_SCOPE_ANSWER,
                source="none",
                disclaimer=DISCLAIMER,
            )

        return LegalAnswer(
            status="answered",
            in_scope=True,
            answer=draft.answer,
            key_points=draft.key_points,
            citations=[],
            jurisdiction_dependent=draft.jurisdiction_dependent,
            seek_professional_advice=True,
            source="llm_general",
            disclaimer=(
                RETRIEVAL_UNAVAILABLE_DISCLAIMER
                if retrieval_unavailable
                else GENERAL_DISCLAIMER
            ),
        )

    