
"""LegalMind end-to-end analysis performance benchmark."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import time

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx


TERMINAL_JOB_STATUSES = {
    "completed",
    "failed",
    "timed_out",
}

TERMINAL_RELEASE_STATUSES = {
    "released",
    "pending_review",
    "rejected",
    "failed",
}


class BenchmarkError(RuntimeError):
    """Benchmark execution or response validation failure."""


def elapsed_ms(started: float) -> int:
    return max(
        0,
        int((time.perf_counter() - started) * 1000),
    )


def percentile(
    values: list[int],
    percent: float,
) -> float | None:
    """Calculate a nearest-rank percentile."""

    if not values:
        return None

    ordered = sorted(values)

    index = max(
        0,
        math.ceil(percent / 100 * len(ordered)) - 1,
    )

    return float(ordered[index])


def positive_int(value: str) -> int:

    resolved = int(value)

    if resolved <= 0:
        raise argparse.ArgumentTypeError(
            "Value must be positive"
        )

    return resolved


def positive_float(value: str) -> float:

    resolved = float(value)

    if not math.isfinite(resolved) or resolved <= 0:
        raise argparse.ArgumentTypeError(
            "Value must be finite and positive"
        )

    return resolved


def parse_arguments() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="Benchmark LegalMind contract analysis"
    )

    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
    )

    parser.add_argument(
        "--document-id",
        action="append",
        required=True,
        help="Ready document ID; may be repeated",
    )

    parser.add_argument(
        "--jurisdiction",
        required=True,
    )

    parser.add_argument(
        "--contract-type",
        required=True,
    )

    parser.add_argument(
        "--runs",
        type=positive_int,
        default=3,
    )

    parser.add_argument(
        "--timeout",
        type=positive_float,
        default=360.0,
    )

    parser.add_argument(
        "--poll-interval",
        type=positive_float,
        default=2.0,
    )

    parser.add_argument(
        "--target-seconds",
        type=positive_float,
        default=60.0,
    )

    parser.add_argument(
        "--token-budget",
        type=positive_int,
        default=40000,
    )

    parser.add_argument(
        "--interval",
        type=positive_float,
        default=60.0,
        help="Delay between independent benchmark runs",
    )

    parser.add_argument(
        "--output",
        default="benchmark_analysis.json",
    )

    parser.add_argument(
        "--gate", choices=("full", "technical"), default="full",
        help="Exit status gate; technical does not certify verification or release",
    )
    return parser.parse_args()


async def request_json(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    **kwargs,
) -> dict[str, Any]:
    """Execute an API request without exposing sensitive data."""

    response = await client.request(
        method,
        path,
        **kwargs,
    )

    if not response.is_success:

        raise BenchmarkError(
            f"{method} {path} failed "
            f"with HTTP {response.status_code}"
        )

    try:

        payload = response.json()

    except ValueError:

        raise BenchmarkError(
            "API returned invalid JSON"
        ) from None

    if not isinstance(payload, dict):

        raise BenchmarkError(
            "API returned an unexpected response structure"
        )

    return payload


async def submit_analysis(
    client: httpx.AsyncClient,
    *,
    document_id: str,
    jurisdiction: str,
    contract_type: str,
) -> str:

    payload = await request_json(
        client,
        "POST",
        "/api/v1/analysis/jobs",
        json={
            "document_id": document_id,
            "mode": "full_analysis",
            "jurisdiction": jurisdiction,
            "contract_type": contract_type,
        },
    )

    job_id = payload.get("job_id")

    if not isinstance(job_id, str) or not job_id:

        raise BenchmarkError(
            "Analysis submission returned no job ID"
        )

    if payload.get("workflow") != "full_analysis":

        raise BenchmarkError(
            "Unexpected submitted workflow"
        )

    return job_id


async def wait_for_completion(
    client: httpx.AsyncClient,
    *,
    job_id: str,
    deadline: float,
    poll_interval: float,
) -> dict[str, Any]:
    """Poll persisted workflow status, not human-review status."""

    while True:

        remaining = deadline - time.monotonic()

        if remaining <= 0:

            raise BenchmarkError(
                f"Benchmark deadline exceeded for job {job_id}"
            )

        try:

            async with asyncio.timeout(remaining):

                report = await request_json(
                    client,
                    "GET",
                    (
                        "/api/v1/observability/"
                        f"performance/jobs/{job_id}"
                    ),
                )

        except TimeoutError:

            raise BenchmarkError(
                f"Benchmark deadline exceeded for job {job_id}"
            ) from None

        if report.get("job_id") != job_id:

            raise BenchmarkError(
                "Performance response job identity mismatch"
            )

        status = report.get("status")

        if status in TERMINAL_JOB_STATUSES:

            return report

        if status not in {"queued", "running"}:

            raise BenchmarkError(
                "Unexpected persisted workflow status"
            )

        await asyncio.sleep(
            min(
                poll_interval,
                max(
                    0.0,
                    deadline - time.monotonic(),
                ),
            )
        )


async def get_release_status(
    client: httpx.AsyncClient,
    job_id: str,
) -> dict[str, Any]:
    """Retrieve the authorized release view."""

    result = await request_json(
        client,
        "GET",
        f"/api/v1/analysis/jobs/{job_id}",
    )

    if result.get("job_id") != job_id:

        raise BenchmarkError(
            "Released result job identity mismatch"
        )

    return result


def extract_verification(
    released: dict[str, Any],
) -> dict[str, Any] | None:
    """Extract non-sensitive verification diagnostics."""

    orchestration = released.get("orchestration")

    if not isinstance(orchestration, dict):
        return None

    verification = orchestration.get("verification")

    if not isinstance(verification, dict):
        return None

    return {
        "result": verification.get("result"),
        "semantic_checked": verification.get(
            "semantic_checked"
        ),
        "semantic_coverage_complete": verification.get(
            "semantic_coverage_complete"
        ),
        "verified_count": verification.get(
            "verified_count"
        ),
        "assessed_items": verification.get(
            "assessed_items"
        ),
        "withheld_count": verification.get(
            "withheld_count"
        ),
        "issue_codes": verification.get(
            "issue_codes",
            [],
        ),
    }


def extract_agents(
    performance: dict[str, Any],
) -> list[dict[str, Any]]:

    return [
        {
            "agent": item.get("agent"),
            "status": item.get("status"),
            "duration_ms": item.get("duration_ms"),
            "llm_calls": item.get("llm_calls"),
            "tokens": item.get("tokens"),
            "error_type": item.get("error_type"),
        }
        for item in performance.get("agents", [])
        if isinstance(item, dict)
    ]


def evaluate_acceptance(
    *,
    performance: dict[str, Any],
    released: dict[str, Any],
    verification: dict[str, Any] | None,
    target_ms: int,
    token_budget: int,
) -> dict[str, Any]:
    """Evaluate observable technical acceptance conditions."""

    duration = performance.get("end_to_end_ms")

    queue_wait = performance.get("queue_wait_ms")

    tokens = performance.get("total_tokens")

    summary = released.get("summary")

    release_status = released.get("status")

    checks = {
        "workflow_completed": (
            performance.get("status") == "completed"
        ),
        "latency_target_met": (
            isinstance(duration, int)
            and duration <= target_ms
        ),
        "queue_target_met": (
            isinstance(queue_wait, int)
            and queue_wait < 5000
        ),
        "reported_tokens_within_budget": (
            isinstance(tokens, int)
            and tokens <= token_budget
        ),
        "agent_execution_successful": (
            bool(performance.get("agents"))
            and all(
                item.get("status") == "ok"
                for item in performance.get("agents", [])
            )
        ),
        "release_status_valid": (
            release_status in TERMINAL_RELEASE_STATUSES
        ),
        "restricted_result_not_exposed": (
            summary is None
            and not released.get("recommendations")
            and released.get("legal_answer") is None
            and released.get("document_answer") is None
            if release_status != "released"
            else True
        ),
        "semantic_verification_passed": (
            (
                verification.get("semantic_checked") is True
                and verification.get("result")
                in {"pass", "pass_with_warnings"}
            )
            if verification is not None
            else None
        ),
        "semantic_coverage_complete": (
            verification.get(
                "semantic_coverage_complete"
            )
            if verification is not None
            else None
        ),
    }

    # LegalMind benchmark gate v2
    # A failed fast job must not count as meeting the latency target.
    checks["latency_target_met"] = (
        checks["workflow_completed"] and checks["latency_target_met"]
    )
    checks["release_status_valid"] = release_status in {
        "released", "pending_review", "rejected"
    }
    technical_names = (
        "workflow_completed", "latency_target_met", "queue_target_met",
        "reported_tokens_within_budget", "agent_execution_successful",
        "release_status_valid", "restricted_result_not_exposed",
    )
    verification_checks = (
        checks["semantic_verification_passed"],
        checks["semantic_coverage_complete"],
    )
    if any(value is False for value in verification_checks):
        verification_status = "failed"
    elif all(value is True for value in verification_checks):
        verification_status = "passed"
    else:
        verification_status = "unknown"
    technical_passed = all(checks[name] is True for name in technical_names)
    return {
        "checks": checks,
        "technical_checks_passed": technical_passed,
        "verification_status": verification_status,
        "automated_checks_passed": (
            technical_passed
            and verification_status == "passed"
            and release_status == "released"
        ),
        "manual_legal_validation_required": True,
    }


async def benchmark_once(
    client: httpx.AsyncClient,
    *,
    args: argparse.Namespace,
    document_id: str,
    run_number: int,
    seen_jobs: set[str],
) -> dict[str, Any]:
    """Execute one independently measured analysis."""

    started = time.perf_counter()

    deadline = (
        time.monotonic() + args.timeout
    )

    job_id: str | None = None

    try:

        submission_started = time.perf_counter()

        async with asyncio.timeout(args.timeout):

            job_id = await submit_analysis(
                client,
                document_id=document_id,
                jurisdiction=args.jurisdiction,
                contract_type=args.contract_type,
            )

        submission_ms = elapsed_ms(
            submission_started
        )

        if job_id in seen_jobs:

            raise BenchmarkError(
                "Existing job reused; this is not "
                "an independent benchmark execution"
            )

        seen_jobs.add(job_id)

        performance = await wait_for_completion(
            client,
            job_id=job_id,
            deadline=deadline,
            poll_interval=args.poll_interval,
        )

        observed_ms = elapsed_ms(started)

        released = await get_release_status(
            client,
            job_id,
        )

        verification = extract_verification(
            released
        )

        acceptance = evaluate_acceptance(
            performance=performance,
            released=released,
            verification=verification,
            target_ms=int(
                args.target_seconds * 1000
            ),
            token_budget=args.token_budget,
        )

        summary = released.get("summary")

        summary_diagnostics = (
            {
                "status": summary.get("status"),
                "key_fact_count": len(
                    summary.get("key_facts") or []
                ),
                "compliance_finding_count": len(
                    summary.get("compliance") or []
                ),
                "limitation_count": len(
                    summary.get("could_not_confirm") or []
                ),
            }
            if isinstance(summary, dict)
            else None
        )

        return {
            "run": run_number,
            "job_id": job_id,
            "workflow_status": performance.get("status"),
            "release_status": released.get("status"),
            "trace_id": performance.get("trace_id"),
            "submission_ms": submission_ms,
            "client_observed_ms": observed_ms,
            "queue_wait_ms": performance.get(
                "queue_wait_ms"
            ),
            "execution_ms": performance.get(
                "execution_ms"
            ),
            "end_to_end_ms": performance.get(
                "end_to_end_ms"
            ),
            "workflow_duration_ms": performance.get(
                "workflow_duration_ms"
            ),
            "total_llm_calls": performance.get(
                "total_llm_calls"
            ),
            "total_tokens": performance.get(
                "total_tokens"
            ),
            "agents": extract_agents(performance),
            "verification": verification,
            "summary": summary_diagnostics,
            "acceptance": acceptance,
        }

    except (
        BenchmarkError,
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        TypeError,
    ) as exc:

        return {
            "run": run_number,
            "job_id": job_id,
            "workflow_status": "benchmark_error",
            "client_observed_ms": elapsed_ms(started),
            "error_type": type(exc).__name__,
            "error": (
                str(exc)
                if isinstance(exc, BenchmarkError)
                else "Benchmark operation failed"
            ),
            "acceptance": {
                "automated_checks_passed": False,
                "manual_legal_validation_required": True,
            },
        }


def aggregate_results(
    results: list[dict[str, Any]],
) -> dict[str, Any]:

    completed = [
        item
        for item in results
        if item.get("workflow_status") == "completed"
    ]

    durations = [
        item["end_to_end_ms"]
        for item in completed
        if isinstance(
            item.get("end_to_end_ms"),
            int,
        )
    ]

    token_counts = [
        item["total_tokens"]
        for item in completed
        if isinstance(
            item.get("total_tokens"),
            int,
        )
    ]

    agent_durations: dict[str, list[int]] = {}

    for item in completed:

        for agent in item.get("agents", []):

            name = agent.get("agent")

            duration = agent.get("duration_ms")

            if (
                isinstance(name, str)
                and isinstance(duration, int)
            ):

                agent_durations.setdefault(
                    name,
                    [],
                ).append(duration)

    slowest_agents = sorted(
        [
            {
                "agent": name,
                "average_ms": round(
                    statistics.mean(values),
                    2,
                ),
                "samples": len(values),
            }
            for name, values in agent_durations.items()
        ],
        key=lambda item: item["average_ms"],
        reverse=True,
    )

    accepted = sum(
        item.get("acceptance", {}).get(
            "automated_checks_passed"
        ) is True
        for item in results
    )

    pending_review = sum(
        item.get("release_status") == "pending_review"
        for item in results
    )

    return {
        "total_runs": len(results),
        "completed_runs": len(completed),
        "failed_or_incomplete_runs": (
            len(results) - len(completed)
        ),
        "pending_human_review": pending_review,
        "automated_acceptance_passed": accepted,
        "technical_acceptance_passed": sum(
            item.get("acceptance", {}).get("technical_checks_passed") is True
            for item in results
        ),
        "verification_status_counts": {
            status: sum(
                item.get("acceptance", {}).get("verification_status", "unknown") == status
                for item in results
            )
            for status in ("passed", "failed", "unknown")
        },
        "total_reported_tokens_all_runs": sum(
            item["total_tokens"] for item in results
            if type(item.get("total_tokens")) is int and item["total_tokens"] >= 0
        ),
        "token_samples_all_runs": sum(
            type(item.get("total_tokens")) is int and item["total_tokens"] >= 0
            for item in results
        ),
        "completion_rate_percent": (
            round(
                len(completed) / len(results) * 100,
                2,
            )
            if results
            else 0
        ),
        "latency_samples": len(durations),
        "average_latency_ms": (
            round(
                statistics.mean(durations),
                2,
            )
            if durations
            else None
        ),
        "minimum_latency_ms": (
            min(durations)
            if durations
            else None
        ),
        "maximum_latency_ms": (
            max(durations)
            if durations
            else None
        ),
        "p50_latency_ms": percentile(durations, 50),
        "p95_latency_ms": percentile(durations, 95),
        "average_reported_tokens": (
            round(
                statistics.mean(token_counts),
                2,
            )
            if token_counts
            else None
        ),
        "slowest_agents": slowest_agents,
        "manual_legal_validation_required": True,
    }


def print_run(
    result: dict[str, Any],
) -> None:

    duration = result.get("end_to_end_ms")

    latency = (
        f"{duration / 1000:.2f}s"
        if isinstance(duration, int)
        else "unavailable"
    )

    print(
        f"Run {result['run']} | "
        f"status={result.get('workflow_status')} | "
        f"release={result.get('release_status')} | "
        f"latency={latency} | "
        f"tokens={result.get('total_tokens')} | "
        f"job={result.get('job_id')}",
        flush=True,
    )


def write_report(
    output: str,
    report: dict[str, Any],
) -> None:

    path = Path(output)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = path.with_name(
        path.name + ".tmp"
    )

    temporary.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary.replace(path)


async def main() -> int:

    args = parse_arguments()

    token = os.environ.get(
        "LEGALMIND_ADMIN_TOKEN",
        "",
    ).strip()

    if not token:

        raise SystemExit(
            "LEGALMIND_ADMIN_TOKEN is required"
        )

    base_url = httpx.URL(args.base_url)

    if (
        base_url.scheme != "https"
        and base_url.host
        not in {"localhost", "127.0.0.1", "::1"}
    ):

        raise SystemExit(
            "HTTPS is required for remote benchmark servers"
        )

    results: list[dict[str, Any]] = []

    seen_jobs: set[str] = set()

    run_number = 0

    total_runs = (
        len(args.document_id) * args.runs
    )

    async with httpx.AsyncClient(
        base_url=args.base_url.rstrip("/"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Cache-Control": "no-store",
        },
        timeout=httpx.Timeout(30.0),
        follow_redirects=False,
    ) as client:

        for document_id in args.document_id:

            for _ in range(args.runs):

                run_number += 1

                result = await benchmark_once(
                    client,
                    args=args,
                    document_id=document_id,
                    run_number=run_number,
                    seen_jobs=seen_jobs,
                )

                results.append(result)

                print_run(result)

                report = {
                    "generated_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "benchmark": "legalmind_full_analysis",
                    "configuration": {
                        "runs_per_document": args.runs,
                        "document_count": len(
                            args.document_id
                        ),
                        "jurisdiction": args.jurisdiction,
                        "contract_type": args.contract_type,
                        "target_seconds": args.target_seconds,
                        "acceptance_gate": args.gate,
                        "token_budget": args.token_budget,
                        "poll_interval_seconds": (
                            args.poll_interval
                        ),
                    },
                    "aggregate": aggregate_results(
                        results
                    ),
                    "results": results,
                    "limitations": [
                        (
                            "Reported tokens exclude uncertain "
                            "provider usage where unavailable."
                        ),
                        (
                            "Concurrent agent durations overlap."
                        ),
                        (
                            "Pending human review does not "
                            "constitute workflow failure."
                        ),
                        (
                            "Automated verification does not "
                            "replace independent legal review."
                        ),
                        (
                            "Small sample percentiles are "
                            "descriptive, not production SLAs."
                        ),
                    ],
                }

                # Persist progress after each run.
                write_report(
                    args.output,
                    report,
                )

                # Do not introduce additional load when
                # a previous job may still be running.
                if (
                    result.get("workflow_status")
                    == "benchmark_error"
                ):

                    print(
                        "Benchmark stopped after an error. "
                        "Inspect the recorded job before retrying."
                    )

                    return 1

                if run_number < total_runs:

                    await asyncio.sleep(
                        args.interval
                    )

    aggregate = aggregate_results(results)

    print(
        json.dumps(
            aggregate,
            indent=2,
        )
    )

    print(
        f"Benchmark report saved: {args.output}"
    )

    gate_key = (
        "technical_acceptance_passed" if args.gate == "technical"
        else "automated_acceptance_passed"
    )
    print(f"Selected acceptance gate: {args.gate}")
    if args.gate == "technical":
        print("Technical acceptance does not certify legal accuracy or release readiness.")
    return 0 if aggregate[gate_key] == total_runs else 1


if __name__ == "__main__":

    raise SystemExit(
        asyncio.run(main())
    )
