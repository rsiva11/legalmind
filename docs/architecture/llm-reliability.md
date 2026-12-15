# LLM admission and execution reliability

LegalMind uses one process-local FIFO token limiter and one shared async Groq
client. SDK retries remain disabled; the application owns each provider
attempt and its token accounting.

## Limits

| Environment variable | Default | Purpose |
| --- | ---: | --- |
| GROQ_ADMISSION_TIMEOUT_SECONDS | 65 | Maximum queue/capacity/cooldown wait per attempt |
| GROQ_TIMEOUT_SECONDS | 30 | Maximum wall-clock provider execution per attempt |
| GROQ_RETRY_TIMEOUT_SECONDS | 60 | Retry phase deadline after the first retryable failure |
| GROQ_CALL_TIMEOUT_SECONDS | 120 | Entire logical call, including admission, I/O and retries |
| GROQ_MAX_RETRIES | 2 | Additional provider attempts (3 total by default) |
| GROQ_TPM_LIMIT | 8000 | Actual provisioned provider token quota |
| GROQ_TPM_SAFETY | 0.9 | Conservative local quota factor |

The earliest applicable deadline wins. The existing workflow execution
deadline remains separate and can cancel an active call earlier. A structured
output operation may make more than one logical LLM call; the workflow and
request-wide token budget still apply. A zero admission allowance allows
immediate admission only. A zero TPM limit disables local token capacity
limiting, not provider cooldown or call deadlines.

The default admission allowance intentionally accommodates a full 60-second
TPM window plus scheduling margin. A shorter allowance may improve failure
latency but can reject legitimate work under the current quota. Tune it with
real workloads; do not inflate the provider quota setting to bypass throttling.

## Failure handling

- 429: respect provider Retry-After and shared cooldown; retry only within
  remaining time and attempt limits.
- Explicit 502/503/504: bounded backoff and application-owned re-admission.
- Other provider errors and ambiguous network/timeout failures: no automatic
  replay at this layer.
- Before dispatch: release request-budget reservation without inventing
  provider usage.
- After dispatch: retain conservative local token reservation and account for
  unreported usage, except explicit 429 which records a rejected attempt.
- External cancellation: propagate unchanged so the workflow can reach its
  existing cancellation/timeout terminal handling.
- Shutdown: close the SDK client after workflow workers stop.

Provider retry attempts can consume quota and, for transient server errors,
possibly incur charges. Request-wide token accounting still applies.
The limiter is process-local; do not treat it as distributed quota enforcement
for multiple replicas. Validate live throughput, latency, completion rate,
and provider quotas separately before commercial deployment.
