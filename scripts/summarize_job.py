"""Print counts and codes (no contract text) from a job saved from Swagger.
In Swagger, run GET /api/v1/dev/jobs/{job_id}, click Download, then:

    python ../scripts/summarize_job.py path\\to\\job.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import get_settings  # noqa: E402
from app.orchestration.task_manager import Job  # noqa: E402
from validate_contract import report  # noqa: E402


def main() -> int:
    job = Job.model_validate_json(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(f"job {job.job_id[:8]}... workflow={job.workflow} status={job.status} failed_step={job.failed_step}")
    if job.result is None:
        print("the job has no result yet")
        return 1
    report(job.result, get_settings(), show_facts=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())