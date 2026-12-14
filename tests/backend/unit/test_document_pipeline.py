"""Real text ingestion, bounded retrieval and evidence grounding."""

import pytest

from app.agents.contract.agent import _ground
from app.agents.contract.schemas import ContractExtraction, ExtractedFact, EvidenceRef
from app.config import get_settings
from app.ingestion.chunker import chunk_document
from app.ingestion.document_loader import load_document
from app.knowledge.context_builder import build_context
from app.knowledge.retriever import _build_result
from app.schemas.document import ParsedDocument, ParsedPage, RetrievedChunk, RetrievalResult


def test_text_file_parsing_and_chunking(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'chunk_max_chars', 120)
    monkeypatch.setattr(settings, 'chunk_overlap_chars', 20)
    path = tmp_path / 'synthetic.txt'
    path.write_text('1. Payment. Fees are payable within 30 days.\n2. Term. The agreement lasts one year.', encoding='utf-8')
    parsed = load_document(path)
    chunks = chunk_document(parsed)
    assert parsed.page_count == 1 and not parsed.needs_ocr
    assert chunks and '30 days' in ' '.join(c.text for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert all(c.page_number == 1 and c.char_count == len(c.text) <= 120 for c in chunks)


def test_chunking_preserves_nonempty_source_page_numbers(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'chunk_max_chars', 100)
    monkeypatch.setattr(settings, 'chunk_overlap_chars', 20)
    parsed = ParsedDocument(source_path='synthetic.pdf', extension='.pdf', page_count=3,
        pages=[ParsedPage(page_number=n,text=t) for n,t in [(1,'First page terms.'),(2,' '),(3,'Third page terms.')]])
    assert [c.page_number for c in chunk_document(parsed)] == [1,3]


def test_retrieval_fails_closed_on_wrong_document():
    with pytest.raises(RuntimeError, match='document mismatch'):
        _build_result(question='Payment?',document_id='d1',top_k=5,minimum_score=0.0,
            hits=[{'document_id':'d2','chunk_index':0,'page_number':1,'text':'Private terms','score':.9}])


def context():
    return build_context(RetrievalResult(question='Contract facts?',found=True,chunks=[
        RetrievedChunk(document_id='d1',chunk_index=0,page_number=1,text='This agreement is effective 1 March 2026.',score=.9),
    ]),max_chars=500)


def test_context_never_splits_evidence():
    result = RetrievalResult(question='Payment?',found=True,chunks=[
        RetrievedChunk(document_id='d1',chunk_index=0,page_number=1,text='A'*500,score=.9),
        RetrievedChunk(document_id='d1',chunk_index=1,page_number=2,text='Payment within 30 days.',score=.8),
    ])
    ctx = build_context(result,max_chars=120)
    assert ctx.truncated and len(ctx.text) <= 120
    assert len(ctx.evidence) == 1 and ctx.evidence[0].text == 'Payment within 30 days.'
    assert ctx.evidence[0].page_number == 2


def test_grounding_preserves_supported_claim_and_rejects_fabricated_quote():
    extraction = ContractExtraction(
        effective_date=ExtractedFact(value='1 March 2026',evidence=[EvidenceRef(label='E1',quote='effective 1 March 2026')]),
        payment_terms=ExtractedFact(value='Unlimited payment period',evidence=[EvidenceRef(label='E1',quote='This text does not exist')]),
    )
    grounded,dropped = _ground(extraction, context())
    assert grounded.effective_date is not None and grounded.payment_terms is None and dropped == 1
