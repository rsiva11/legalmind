"""Build bounded evidence contexts without splitting source chunks."""

from app.config import get_settings
from app.schemas.document import BuiltContext, EvidenceItem, RetrievalResult

_PREFIX = "<evidence>\n"
_SUFFIX = "\n</evidence>"
_SEPARATOR = "\n\n"


def build_context(result: RetrievalResult, max_chars: int | None = None) -> BuiltContext:
    budget = get_settings().context_max_chars if max_chars is None else max_chars
    evidence: list[EvidenceItem] = []
    blocks: list[str] = []
    used = len(_PREFIX) + len(_SUFFIX)
    truncated = False

    for chunk in result.chunks:
        label = f"E{len(evidence) + 1}"
        block = f"[{label}] (page {chunk.page_number})\n{chunk.text}"
        cost = len(block) + (len(_SEPARATOR) if blocks else 0)
        if used + cost > budget:
            truncated = True
            continue
        blocks.append(block)
        used += cost
        evidence.append(EvidenceItem(
            label=label,
            document_id=chunk.document_id,
            chunk_index=chunk.chunk_index,
            page_number=chunk.page_number,
            text=chunk.text,
            score=chunk.score,
        ))

    return BuiltContext(
        text=_PREFIX + _SEPARATOR.join(blocks) + _SUFFIX if blocks else "",
        evidence=evidence,
        truncated=truncated,
        guardrail_findings=list(result.guardrail_findings),
    )
