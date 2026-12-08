
import pytest

from app.ingestion.metadata_extractor import extract_metadata, enrich_chunks
from app.schemas.document import Chunk, ChunkMetadata


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The agreement may be terminated by either party.", "termination"),
        ("All confidential information must be protected.", "confidentiality"),
        ("Invoices must be paid within 30 days.", "payment"),
        ("Neither party shall be liable for indirect damages.", "liability"),
        ("The supplier shall indemnify the customer.", "indemnity"),
        ("This agreement automatically renews annually.", "renewal"),
        ("This agreement is governed by the laws of India.", "governing_law"),
        ("Disputes shall be resolved through arbitration.", "dispute_resolution"),
        ("All intellectual property belongs to the company.", "intellectual_property"),
        ("Neither party is liable for force majeure events.", "force_majeure"),
        ("Personal data shall be processed in accordance with GDPR.", "data_protection"),
        ("The supplier warrants that the services are fit for purpose.", "warranties"),
        ("All notices must be delivered in writing.", "notices"),
    ],
)
def test_extracts_supported_clause_categories(text, expected):
    metadata = extract_metadata(text)

    assert expected in metadata.clause_types


def test_extracts_numeric_and_written_out_durations():
    text = (
        "Payment is due within 30 days. "
        "The agreement continues for thirty days. "
        "The renewal period is twelve (12) months. "
        "The initial term is one year."
    )

    metadata = extract_metadata(text)

    assert "30 days" in metadata.durations
    assert "thirty days" in metadata.durations
    assert "twelve (12) months" in metadata.durations
    assert "one year" in metadata.durations


def test_extracts_supported_date_formats_without_reformatting():
    text = (
        "Effective March 5, 2026. "
        "Signed on 5th March 2026. "
        "Commencing 2026-03-05."
    )

    metadata = extract_metadata(text)

    assert "March 5, 2026" in metadata.dates
    assert "5th March 2026" in metadata.dates
    assert "2026-03-05" in metadata.dates


def test_preserves_numeric_date_expression():
    text = "The agreement starts on 05/03/2026."

    metadata = extract_metadata(text)

    assert "05/03/2026" in metadata.dates


def test_extracts_currency_formats():
    text = (
        "The fee is USD 1,200.50. "
        "The deposit is INR 50000. "
        "The additional charge is ₹ 2,500. "
        "The annual fee is € 300. "
        "The penalty is £ 100."
    )

    metadata = extract_metadata(text)

    assert "USD 1,200.50" in metadata.money
    assert "INR 50000" in metadata.money
    assert "₹ 2,500" in metadata.money
    assert "€ 300" in metadata.money
    assert "£ 100" in metadata.money


def test_extracts_multiple_metadata_categories():
    text = (
        "This agreement is effective March 5, 2026. "
        "The customer shall pay USD 1,200 within thirty days. "
        "The supplier warrants that the services are fit for purpose."
    )

    metadata = extract_metadata(text)

    assert "March 5, 2026" in metadata.dates
    assert "USD 1,200" in metadata.money
    assert "thirty days" in metadata.durations
    assert "payment" in metadata.clause_types
    assert "warranties" in metadata.clause_types


def test_deduplicates_repeated_metadata():
    text = (
        "Payment is due within 30 days. "
        "A further payment is also due within 30 days."
    )

    metadata = extract_metadata(text)

    assert metadata.durations.count("30 days") == 1


def test_empty_text_returns_empty_metadata():
    metadata = extract_metadata("")

    assert metadata == ChunkMetadata(
        clause_types=[],
        dates=[],
        money=[],
        durations=[],
    )


def test_unrelated_text_returns_empty_metadata():
    metadata = extract_metadata(
        "The blue building is located near the river."
    )

    assert metadata.clause_types == []
    assert metadata.dates == []
    assert metadata.money == []
    assert metadata.durations == []


def test_enrich_chunks_preserves_chunk_content_and_adds_metadata():
    original = Chunk(
        chunk_index=0,
        page_number=1,
        text="Payment of USD 500 is due within 30 days.",
        char_count=43,
    )

    enriched = enrich_chunks([original])

    assert len(enriched) == 1
    assert enriched[0].chunk_index == original.chunk_index
    assert enriched[0].page_number == original.page_number
    assert enriched[0].text == original.text
    assert enriched[0].char_count == original.char_count

    assert "payment" in enriched[0].metadata.clause_types
    assert "USD 500" in enriched[0].metadata.money
    assert "30 days" in enriched[0].metadata.durations

    # Original chunk should remain unchanged.
    assert original.metadata == ChunkMetadata()


def test_enrich_chunks_handles_empty_list():
    assert enrich_chunks([]) == []
