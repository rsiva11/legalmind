from datetime import datetime, timedelta, timezone
from app.services.historical_observability import JobWindow, job_pipeline


def test_window_pipeline_uses_finished_time_and_exclusive_end():
    end = datetime(2026, 12, 14, tzinfo=timezone.utc)
    start = end - timedelta(minutes=5)
    pipeline = job_pipeline((start, end))
    assert pipeline[1]["$project"]["window_finished"]["$convert"]["input"] == "$finished_at"
    assert pipeline[2]["$match"]["window_finished"] == {"$gte": start, "$lt": end}


def test_all_jobs_counted_beyond_recent_limit_and_failed_usage_included():
    end = datetime(2026, 12, 14, tzinfo=timezone.utc)
    start = end - timedelta(hours=1)
    totals = JobWindow("openai/gpt-oss-120b")
    for index in range(12):
        totals.consume({"_id": str(index), "workflow": "full_analysis", "status": "failed" if index == 0 else "completed",
                        "finished_at": start.isoformat(), "result": {"steps": [{"agent": "risk", "tokens": 101, "llm_calls": 1, "status": "ok"}]}})
    totals.consume({"_id": "no_usage", "status": "timed_out"})
    data = totals.response((start, end))
    assert data["job_runs"] == 13 and data["recorded_jobs"] == 12
    assert data["jobs_without_recorded_steps"] == 1 and data["job_failures"] == 1
    assert len(data["recent_jobs"]) == 10 and data["workflow_costs"][0]["count"] == 12
    assert data["total_tokens"] == 1212 and data["prompt_tokens"] + data["completion_tokens"] == 1212
    assert data["total_llm_calls"] == 12
    assert data["estimated_cost_usd"] == data["cost_by_agent_usd"]["risk"] == data["workflow_costs"][0]["cost"]


def test_empty_window_has_zero_counts_and_unknown_rates():
    now = datetime.now(timezone.utc)
    data = JobWindow("openai/gpt-oss-120b").response((now - timedelta(minutes=5), now))
    assert data["total_tokens"] == 0 and data["recent_jobs"] == []
    assert data["job_success_rate"] is None and data["job_avg_execution_ms"] is None
