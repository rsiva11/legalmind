# Agent orchestration

The router accepts `legal_question`, `document_qa` and `full_analysis`. Full analysis requires a ready document and the jurisdiction/contract-type pair. An incomplete rule-scope request is rejected before admission. Equivalent active requests for the same authenticated actor and document revision are deduplicated. The user polls the job API for progress and release state.

```mermaid
flowchart TD
    A[Authorized full analysis] --> B[Retrieve evidence and load governed rules]
    B --> C[Contract extraction]
    C --> D[Optional risk fact recovery]
    D --> E[Research if enabled]
    D --> F[Compliance assessment]
    D --> G[Risk assessment]
    E --> H[Screen assessment output]
    F --> H
    G --> H
    H --> I[Evidence and semantic verification]
    I --> J[Recompute verified rule outcomes]
    J --> K[Deterministic summary and screening]
    K --> L{Human review required?}
    L -->|Yes| M[Hold result for authorized review]
    L -->|No| N[Release-safe result]
    M -->|Valid approval or permitted modification| N
    M -->|Reject| O[Rejected result]
    B -. fatal failure .-> X[Failed job]
    C -. fatal failure .-> X
    I -. fatal failure .-> X
```

| Stage | Function |
| --- | --- |
| Preparation | Retrieve guarded evidence and validate approved/eligible rule snapshots concurrently |
| Contract | Extract facts, clauses and obligations; ground quotations and numeric claims |
| Recovery | Obtain supplemental evidence for relevant missing risk facts where enabled |
| Research | Retrieve relevant legal knowledge when enabled; results are not assumed authoritative |
| Compliance | Evaluate configured policy criteria |
| Risk | Evaluate risk criteria, retain coverage and unresolved outcomes |
| Verification | Check claims and evidence, with bounded semantic batches; recompute governed outcomes |
| Summary | Generate a plain-English overview, facts, limitations and recommendations from available verified findings |
| Release | Validate identities and verification state; hold results where review is required |

The current extraction policy does not silently accept failed required extraction stages. Nonfatal assessment failures and insufficient evidence remain visible as limitations, not fabricated findings. A completed workflow can remain pending review. A rejected or failed job is not a released report. Approval does not turn unsupported claims into verified facts; release projection still applies safeguards. The general legal assistant and document Q&A follow their own request routes and use guarded retrieval.

The observed three-run baseline was limited by the 7,200 effective local TPM budget (8,000 configured, 0.9 safety). Provider quota, retries and output validity matter independently of job queue time. Preserve verification and the rate limiter while improving reliability; do not change quota without provider confirmation.
