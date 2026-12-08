
from app.config import get_settings
from app.schemas.document import BuiltContext, EvidenceItem, RetrievalResult


def build_context(result: RetrievalResult, max_chars: int | None = None) -> BuiltContext:
    budget = (
        get_settings().context_max_chars
        if max_chars is None
        else max_chars
    )

    evidence: list[EvidenceItem] = []
    blocks: list[str] = []
    truncated = False

    for chunk in result.chunks:
        label = f"E{len(evidence) + 1}"
        block = f"[{label}] (page {chunk.page_number})\n{chunk.text}"

        # Measure the complete rendered context, including wrappers
        # and separators, before accepting the candidate chunk.
        candidate_body = "\n\n".join([*blocks, block])
        candidate_text = (
            "<evidence>\n" + candidate_body + "\n</evidence>"
        )

        if len(candidate_text) > budget:
            truncated = True
            continue

        blocks.append(block)
        evidence.append(
            EvidenceItem(
                label=label,
                document_id=chunk.document_id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                text=chunk.text,
                score=chunk.score,
            )
        )

    text = (
        "<evidence>\n" + "\n\n".join(blocks) + "\n</evidence>"
        if blocks
        else ""
    )

    return BuiltContext(
        text=text,
        evidence=evidence,
        truncated=truncated,
        guardrail_findings=list(result.guardrail_findings),
    )
