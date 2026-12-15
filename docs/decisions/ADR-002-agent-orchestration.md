# ADR-002: Explicit asynchronous multi-agent orchestration

Status: Implemented design, recorded retrospectively on 2026-12-15.

## Context

Contract analysis has dependent extraction, rule assessment, research,
verification and summary stages. The browser must remain responsive and
cannot be trusted to decide whether a result may be released.

## Decision

Use explicit workflow modes (legal_question, document_qa, full_analysis),
typed agent inputs/outputs, TaskManager background execution and persistent
Job records. Scope full analysis to a ready owned document and a valid
jurisdiction/contract type. Atomically deduplicate equivalent active
analyses, record agent usage/progress and apply bounded concurrency,
execution deadlines and provider retry limits. Independent eligible
stages may run concurrently without bypassing dependent verification.
Use a separate review/release projection for user-facing results.

## Alternatives considered

A single unstructured LLM prompt would simplify the call graph but weaken
evidence traceability, rule governance and failure isolation. A fully
autonomous agent loop could adapt dynamically but makes execution bounds,
reproducibility and explicit release decisions harder to enforce.
Distributed execution is deferred until leases, recovery, durable dispatch
and shared rate limiting are designed and tested.

## Consequences

Multiple stages can increase latency and token consumption; incomplete
evidence remains a visible limitation. Stored completed jobs can require
review or fail the release gate. The queue and orphan recovery are
single-instance oriented. Preserve verification and review when tuning
performance. Measure end-to-end completion, latency, coverage, token usage
and release safety together.
