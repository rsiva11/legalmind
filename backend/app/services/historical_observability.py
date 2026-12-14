"""Windowed job accounting: terminal-job attribution, no live-counter mixing."""
from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.database.mongodb import get_database
from app.llm.model_config import get_model_pricing

COVERAGE = "terminal_jobs_finished_in_window"
TERMINAL = ("completed", "failed", "timed_out")
RECENT_LIMIT = 10


def utc_datetime(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # MongoDB returns BSON dates as naive UTC by default.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def count(value):
    return value if type(value) is int and value >= 0 else 0


def duration(start, end):
    start, end = utc_datetime(start), utc_datetime(end)
    if start is None or end is None or end < start:
        return None
    return (end - start).total_seconds() * 1000


def job_pipeline(window):
    start, end = window
    return [
        {"$match": {"status": {"$in": list(TERMINAL)}}},
        {"$project": {"workflow": 1, "status": 1, "created_at": 1,
                      "started_at": 1, "finished_at": 1, "result.steps": 1,
                      "window_finished": {"$convert": {"input": "$finished_at", "to": "date", "onError": None, "onNull": None}}}},
        {"$match": {"window_finished": {"$gte": start, "$lt": end}}},
        {"$sort": {"window_finished": -1, "_id": -1}},
    ]


class JobWindow:
    def __init__(self, model):
        self.model = model
        self.pricing = get_model_pricing(model)
        self.statuses = dict.fromkeys(TERMINAL, 0)
        self.agents = {}
        self.workflows = {}
        self.recent = []
        self.calls = self.tokens = self.prompt = 0
        self.runs = self.failures = 0
        self.recorded_jobs = 0
        self.timings = {key: [0.0, 0] for key in ("queue", "execution", "end_to_end")}

    def price(self, prompt, total):
        return (prompt * self.pricing.input_per_million_usd + (total - prompt) * self.pricing.output_per_million_usd) / 1_000_000

    def consume(self, job):
        status = job.get("status")
        if status not in self.statuses:
            return
        self.statuses[status] += 1
        finished = utc_datetime(job.get("window_finished") or job.get("finished_at"))
        for key, start, end in (
            ("queue", job.get("created_at"), job.get("started_at")),
            ("execution", job.get("started_at"), finished),
            ("end_to_end", job.get("created_at"), finished),
        ):
            ms = duration(start, end)
            if ms is not None:
                self.timings[key][0] += ms
                self.timings[key][1] += 1
        result = job.get("result")
        steps = result.get("steps") if isinstance(result, dict) else None
        # Failed/timeout jobs without persisted usage are not treated as measured zero cost.
        if not isinstance(steps, list) or not steps:
            return
        self.recorded_jobs += 1
        job_tokens = job_calls = job_prompt = 0
        for step in steps:
            if not isinstance(step, dict):
                continue
            tokens = count(step.get("tokens"))
            calls = count(step.get("llm_calls"))
            # Same per-step split drives every total and breakdown.
            prompt = tokens * 3 // 4
            name = str(step.get("agent") or "unknown")
            totals = self.agents.setdefault(name, [0, 0])
            totals[0] += tokens
            totals[1] += prompt
            job_tokens += tokens
            job_calls += calls
            job_prompt += prompt
            self.runs += 1
            self.failures += int(step.get("status") == "failed")
        self.tokens += job_tokens
        self.calls += job_calls
        self.prompt += job_prompt
        workflow = str(job.get("workflow") or "unknown")
        totals = self.workflows.setdefault(workflow, [0, 0, 0])
        totals[0] += 1
        totals[1] += job_tokens
        totals[2] += job_prompt
        if len(self.recent) < RECENT_LIMIT:
            self.recent.append({
                "job_id": str(job["_id"]), "workflow": workflow, "status": status,
                "tokens": job_tokens, "llm_calls": job_calls,
                "estimated_cost_usd": round(self.price(job_prompt, job_tokens), 6),
                "created_at": utc_datetime(job.get("created_at")), "finished_at": finished,
            })

    def response(self, window):
        jobs = sum(self.statuses.values())
        total = round(self.price(self.prompt, self.tokens), 6)
        return {
            "coverage": COVERAGE, "window_start": window[0].isoformat(), "window_end": window[1].isoformat(),
            "model": self.model, "total_llm_calls": self.calls, "total_tokens": self.tokens,
            "prompt_tokens": self.prompt, "completion_tokens": self.tokens - self.prompt,
            "estimated_cost_usd": total, "cost_by_model_usd": {self.model: total},
            "cost_by_agent_usd": {name: round(self.price(prompt, tokens), 6) for name, (tokens, prompt) in self.agents.items()},
            "tokens_by_agent": {name: pair[0] for name, pair in self.agents.items()},
            "workflow_costs": [{"name": name, "count": n, "tokens": tokens, "cost": round(self.price(prompt, tokens), 6)}
                               for name, (n, tokens, prompt) in self.workflows.items()],
            "recent_jobs": self.recent, "recorded_jobs": self.recorded_jobs,
            "jobs_without_recorded_steps": jobs - self.recorded_jobs,
            "job_runs": jobs, "job_completions": self.statuses["completed"],
            "job_failures": self.statuses["failed"], "job_timeouts": self.statuses["timed_out"],
            "job_success_rate": self.statuses["completed"] / jobs if jobs else None,
            "agent_runs": self.runs, "agent_failures": self.failures,
            "agent_failure_rate": self.failures / self.runs if self.runs else None,
            **{f"job_avg_{key}_ms": round(total_ms / n, 2) if n else None
               for key, (total_ms, n) in self.timings.items()},
        }


async def historical_job_snapshot(window: tuple[datetime, datetime]) -> dict[str, Any]:
    settings = get_settings()
    summary = JobWindow(settings.groq_model)
    cursor = await get_database()[settings.jobs_collection].aggregate(job_pipeline(window), allowDiskUse=True)
    try:
        async for job in cursor:
            summary.consume(job)
    finally:
        await cursor.close()
    return summary.response(window)
