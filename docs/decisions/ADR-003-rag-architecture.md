# ADR-003: Document-scoped RAG and separate legal knowledge

Status: Implemented design, recorded retrospectively on 2026-12-15.

## Context

Contract findings must refer to the correct uploaded document. Legal
research sources have different provenance, jurisdiction, version and
permissions from private contract content. Mixing their vectors can
produce cross-document disclosure or unsupported legal conclusions.

## Decision

Parse PDF/DOCX/TXT, clean and split text into chunks, enrich metadata,
apply document guardrails and generate normalized sentence-transformer
embeddings. Store contract chunks separately from manifest-governed legal
knowledge. Use MongoDB cosine vector indexes with document_id and
source_id filters, validate returned document identity, and carry page
and chunk references into evidence-based workflows. Legal source manifests
record hashes, provenance, jurisdiction and terms-review assertions;
replace a source transactionally. Verify evidence and governed outcomes
before generating released findings. Reject scanned-only documents when
OCR is required rather than indexing empty text.

## Alternatives considered

An unfiltered common index would be simpler but unacceptable for ownership
and provenance boundaries. Keyword-only retrieval would be easier to
operate but may miss semantic matches. A separate vector service or
hybrid reranking pipeline could be evaluated later against measured
retrieval quality; neither is assumed implemented.

## Consequences

Vector search availability, embedding compatibility, asynchronous indexing
and evidence coverage affect readiness and legal accuracy. Private text
and embeddings remain sensitive data. Index readiness is not semantic
retrieval correctness. Source permissions and current law require human
review; the manifest cannot establish those facts by itself. Evaluate
citation precision, recall, source quality and cross-account isolation
before commercial release.
