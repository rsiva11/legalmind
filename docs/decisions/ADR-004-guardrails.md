# ADR-004: Layered guardrails, authorization and release

Status: Implemented design, recorded retrospectively on 2026-12-15.

## Context

Uploaded contracts, user questions, retrieved passages and model outputs
are untrusted. Legal analysis can be incomplete, incorrect, or manipulated.
Authorization and review decisions must not depend on an LLM instruction.

## Decision

Use signed JWTs with database-validated activation, role and session
version; enforce owner-scoped personal resource access regardless of admin
role. Reserve administration, audit and review for explicit authorized
routes. Disable development keys/routes outside opted-in development.
Validate uploads and requests, apply document/input/retrieval/output
guardrails, govern rules through versioned and hash-checked manifests,
and verify evidence before recomputing rule outcomes. Use explicit
allow/flag/block results and withhold unverified findings. Human review
uses restricted decisions; approval does not bypass release checks.
Keep raw workflow state out of ordinary result APIs. Give Prometheus
its own machine credential rather than a user token.

## Alternatives considered

Prompt-only safety is insufficient for authorization, rule integrity and
release control. Unconditional automatic publication would hide uncertainty.
Requiring a human to approve every result would increase operational load
and still would not repair unsupported evidence. The implemented escalation
policy combines automated checks and required review where applicable.

## Consequences

Some requests fail or produce gaps; these are not evidence of compliance
or an absence of risk. Guardrails cannot guarantee detection of all
injections or personal identifiers. Chat questions and uploads remain
sensitive. Monitoring UIs and provider data transfers require private
access and a reviewed data-handling policy. Retention, security testing,
legal validation and commercial release approval remain necessary.
