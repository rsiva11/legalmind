from api_fixture import ANSWER, REVIEWER, USER, make_api, submit, wait_result


def start(api):
    job_id = submit(api, {"question": "What is a notice period?"}).json()["job_id"]
    wait_result(api, job_id)
    return job_id


def test_dev_job_detail_returns_the_full_stored_job(monkeypatch):
    with make_api(monkeypatch, dev=True) as api:
        job_id = start(api)
        r = api.client.get(f"/api/v1/dev/jobs/{job_id}", headers=REVIEWER)
        body = r.json()
        assert r.status_code == 200 and (body["job_id"], body["status"]) == (job_id, "completed")
        assert body["result"]["legal_answer"]["answer"] == ANSWER
        assert "question" not in body["result"] and body["result"]["question_masked"] == "What is a notice period?"


def test_dev_job_detail_needs_the_reviewer_key(monkeypatch):
    with make_api(monkeypatch, dev=True) as api:
        url = f"/api/v1/dev/jobs/{start(api)}"
        assert api.client.get(url).status_code == 401
        assert api.client.get(url, headers=USER).status_code == 403


def test_dev_job_detail_for_unknown_jobs_and_when_disabled(monkeypatch):
    with make_api(monkeypatch, dev=True) as api:
        missing = api.client.get("/api/v1/dev/jobs/" + "0" * 32, headers=REVIEWER)
        assert (missing.status_code, missing.json()["detail"]) == (404, "Job not found")
    with make_api(monkeypatch, dev=False) as api:
        absent = api.client.get("/api/v1/dev/jobs/" + "0" * 32, headers=REVIEWER)
        assert (absent.status_code, absent.json()["detail"]) == (404, "Not Found")