# ADR-001: Application technology stack

Status: Implemented design, recorded retrospectively on 2026-12-15.
Scope: LegalMind staging/reference architecture. This record does not assert
formal organizational approval.

## Context

LegalMind combines document processing, legal retrieval, governed workflow
execution, human review, reporting and a browser interface. The existing
deployment must remain operable on a single backend without unnecessary
distributed infrastructure.

## Decision

Use React/Vite/Tailwind for the UI, FastAPI and Pydantic for typed Python
APIs, PyMongo async access to vector-capable MongoDB, Sentence Transformers
for embeddings, Groq for configured LLM inference, ReportLab for PDF export,
and Docker Compose with Nginx, OpenTelemetry, Jaeger and Prometheus for
the staging stack. Use a modular monolith with models/schemas, services,
controllers, API routers and a central application registration point.
The optional Kubernetes reference reuses application images, but is not
a production cluster or a horizontally scalable backend.

## Alternatives considered

Separate microservices and a distributed job broker would introduce
independent scaling and failure isolation, but also require durable
queue semantics, worker leases and distributed quota controls that are
not currently implemented. A separate relational and vector database
would require additional synchronization and operational ownership.

## Consequences

A single service is simpler to deploy and reason about, but has downtime
during backend replacement and cannot safely scale by adding workers.
MongoDB must provide search-index management and transactions. Provider
latency and token quotas affect completion rate. Versions and image
references require reproducibility/security review; supported persistent
tracing, TLS and backups remain release gates.

Review when distributed execution, new provider requirements or
validated throughput targets require a different architecture.
