
import pytest

from app.config import get_settings
from app.ingestion.chunker import (
    _split_long,
    _split_sections,
    chunk_document,
)
from app.schemas.document import ParsedDocument, ParsedPage


def make_document(*pages):
    return ParsedDocument(
        source_path="contract.txt",
        extension=".txt",
        page_count=len(pages),
        pages=[
            ParsedPage(page_number=number, text=text)
            for number, text in enumerate(pages, start=1)
        ],
    )


def configure_chunks(monkeypatch, max_chars=100, overlap=20):
    settings = get_settings()
    monkeypatch.setattr(settings, "chunk_max_chars", max_chars)
    monkeypatch.setattr(settings, "chunk_overlap_chars", overlap)


def test_detects_numbered_contract_sections():
    text = (
        "Agreement introduction\n"
        "1. Definitions\n"
        "1.1 Meaning of terms\n"
        "2. Payment obligations\n"
    )

    sections = _split_sections(text)

    assert len(sections) == 4
    assert sections[0] == "Agreement introduction"
    assert sections[1].startswith("1. Definitions")
    assert sections[2].startswith("1.1 Meaning")
    assert sections[3].startswith("2. Payment")


def test_detects_article_and_section_headings():
    text = (
        "Introduction\n"
        "ARTICLE I General Terms\n"
        "SECTION 2 Payment\n"
    )

    sections = _split_sections(text)

    assert len(sections) == 3
    assert sections[1].startswith("ARTICLE I")
    assert sections[2].startswith("SECTION 2")


def test_text_without_headings_remains_one_section():
    text = "This is a contract without numbered headings."

    assert _split_sections(text) == [text]


def test_does_not_split_numbered_text_inside_a_line():
    text = "The agreement references 1. payment and 2. termination."

    assert _split_sections(text) == [text]


def test_empty_pages_are_ignored(monkeypatch):
    configure_chunks(monkeypatch)

    document = make_document(
        "First page content.",
        "   \n",
        "Third page content.",
    )

    chunks = chunk_document(document)

    assert len(chunks) == 2
    assert [chunk.page_number for chunk in chunks] == [1, 3]


def test_chunks_preserve_correct_page_numbers(monkeypatch):
    configure_chunks(monkeypatch)

    document = make_document(
        "First page contract terms.",
        "Second page contract terms.",
    )

    chunks = chunk_document(document)

    assert [chunk.page_number for chunk in chunks] == [1, 2]


def test_chunk_indexes_are_sequential(monkeypatch):
    configure_chunks(monkeypatch, max_chars=40, overlap=10)

    document = make_document(
        "A" * 100,
        "B" * 100,
    )

    chunks = chunk_document(document)

    assert [chunk.chunk_index for chunk in chunks] == list(
        range(len(chunks))
    )


def test_every_chunk_respects_maximum_size(monkeypatch):
    configure_chunks(monkeypatch, max_chars=50, overlap=10)

    document = make_document("A" * 250)

    chunks = chunk_document(document)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 50 for chunk in chunks)
    assert all(chunk.char_count == len(chunk.text) for chunk in chunks)


def test_hard_split_preserves_source_content_with_overlap():
    text = "A" * 130

    chunks = _split_long(text, max_chars=50, overlap=10)

    assert len(chunks) == 3
    assert all(len(chunk) <= 50 for chunk in chunks)

    assert chunks[0][:] == text[:50]
    assert chunks[1][:] == text[40:90]
    assert chunks[2][:] == text[80:130]


def test_hard_split_preserves_content_when_overlap_is_zero():
    text = "A" * 130

    chunks = _split_long(text, max_chars=50, overlap=0)

    assert chunks == [
        text[:50],
        text[50:100],
        text[100:],
    ]


def test_sentence_splitting_keeps_chunks_within_limit(monkeypatch):
    configure_chunks(monkeypatch, max_chars=60, overlap=15)

    text = (
        "First contractual sentence. "
        "Second contractual sentence. "
        "Third contractual sentence. "
        "Fourth contractual sentence."
    )

    document = make_document(text)
    chunks = chunk_document(document)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 60 for chunk in chunks)


def test_small_sections_are_combined_when_they_fit(monkeypatch):
    configure_chunks(monkeypatch, max_chars=120, overlap=20)

    document = make_document(
        "1. Term. Agreement lasts one year.\n"
        "2. Payment. Fees are due within thirty days."
    )

    chunks = chunk_document(document)

    assert len(chunks) == 1
    assert "1. Term." in chunks[0].text
    assert "2. Payment." in chunks[0].text


def test_oversized_section_is_split_without_losing_page_number(monkeypatch):
    configure_chunks(monkeypatch, max_chars=50, overlap=10)

    document = make_document(
        "A" * 150,
    )

    chunks = chunk_document(document)

    assert len(chunks) > 1
    assert all(chunk.page_number == 1 for chunk in chunks)


def test_chunking_empty_document_returns_empty_list(monkeypatch):
    configure_chunks(monkeypatch)

    document = make_document("", "  ", "\n")

    assert chunk_document(document) == []


def test_chunking_preserves_original_page_content(monkeypatch):
    configure_chunks(monkeypatch, max_chars=50, overlap=10)

    text = "A" * 130
    document = make_document(text)

    chunks = chunk_document(document)

    assert chunks[0].text.startswith(text[:40])
    assert chunks[-1].text.endswith(text[-10:])

def test_sentence_split_handles_zero_overlap():
    text = "First sentence. Second sentence."

    chunks = _split_long(text, max_chars=28, overlap=0)

    assert chunks == [
        "First sentence.",
        "Second sentence.",
    ]