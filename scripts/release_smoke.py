"""Live release smoke check. Use only dedicated accounts and a staging database."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import os
import re
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

API = "/api/v1"
CONTRACT = b"""Synthetic Service Agreement for release testing only.
1. Parties. Example Client Ltd and Example Supplier Ltd enter this agreement.
2. Services. Supplier shall provide software maintenance services.
3. Term. The agreement starts on 1 January 2027 and ends on 31 December 2027.
4. Payment. Client shall pay INR 50000 per month within 30 days of invoice.
5. Confidentiality. Each party shall keep confidential information private for three years.
6. Termination. Either party may terminate with 30 days written notice.
7. Liability. Each party's total liability is limited to fees paid during the previous 12 months.
8. Disputes. The parties agree to resolve disputes by arbitration in Chennai, India.
9. Governing law. The laws of India govern this agreement.
"""


class Failure(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def check(client, method, path, expected=200, *, label=None, **kwargs):
    response = client.request(method, path, **kwargs)
    codes = (expected,) if isinstance(expected, int) else expected
    require(response.status_code in codes,
            f"{label or path}: HTTP {response.status_code}; expected {codes}")
    return response


def login(client, prefix, expected_role):
    email = os.environ.get(prefix + "_EMAIL", "")
    password = os.environ.get(prefix + "_PASSWORD", "")
    require(email and password, f"Set {prefix}_EMAIL and {prefix}_PASSWORD")
    result = check(client, "POST", API + "/auth/login", label=prefix + " login",
                   json={"email": email, "password": password}).json()
    token = result.get("access_token")
    require(bool(token), prefix + ": no access token")
    headers = {"Authorization": "Bearer " + token}
    profile = check(client, "GET", API + "/auth/me", headers=headers).json()
    require(profile.get("role") == expected_role, prefix + ": unexpected role")
    require(profile.get("is_active") is True, prefix + ": inactive account")
    return headers, profile["user_id"]


def checked_id(value, label):
    require(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value),
            f"Invalid {label} returned by API")
    return value


def check_diagnostics(client, gateway):
    """Check actual gateway blocks, or backend authentication when used directly."""
    check(client, "GET", "/metrics", 404 if gateway else (401, 404, 503))
    check(client, "GET", "/health/details", 404 if gateway else 401)
    if gateway:
        for path in ("/docs", "/redoc", "/openapi.json", "/api/v1/dev", "/api/v1/dev/flagged-job"):
            check(client, "GET", path, 404)


def poll(client, path, headers, timeout, waiting):
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Failure(f"Polling deadline exceeded: {path}")
        body = check(client, "GET", path, headers=headers, timeout=min(45.0, remaining)).json()
        require(isinstance(body, dict) and isinstance(body.get("status"), str),
                "Unexpected polling response")
        if body["status"] not in waiting:
            return body
        time.sleep(min(2, max(0, deadline - time.monotonic())))


def resolve_job(client, job, user, admin, timeout, approve):
    path = API + "/analysis/jobs/" + job
    result = poll(client, path, user, timeout, {"running"})
    if result.get("status") == "pending_review":
        detail = check(client, "GET", API + "/review/" + job, headers=admin).json()
        require(isinstance(detail, dict), "Review detail is not an object")
        if result.get("workflow") == "full_analysis":
            for suffix in ("/reports/" + job, "/reports/" + job + "/pdf",
                           "/reports/" + job + "/markdown", "/risks/" + job,
                           "/compliance/" + job):
                check(client, "GET", API + suffix, 409, headers=user)
        print("PASS: pending human review is accessible to the administrator")
        if not approve:
            raise Failure("Synthetic job awaits manual review: " + job +
                          ". Inspect this job in the review workspace. A new smoke run creates new records; "
                          "it does not resume this job.")
        check(client, "POST", API + "/review/" + job + "/decision", headers=admin,
              json={"decision": "approve", "note": "Dedicated staging synthetic release smoke test."})
        result = check(client, "GET", path, headers=user).json()
        require(result.get("reviewed") is True, "Approval was not recorded")
    require(result.get("status") == "released", "Job not released: " + job +
            " (" + str(result.get("status")) + ")")
    return result


def run(args):
    url = urlsplit(args.base_url)
    require(url.scheme in {"http", "https"} and bool(url.hostname)
            and not url.username and not url.password and not url.query and not url.fragment
            and url.path in {"", "/"}, "Use an origin URL without credentials or path")
    require(url.scheme == "https" or url.hostname in {"localhost", "127.0.0.1", "::1"},
            "HTTPS is required for non-loopback environments")
    require(args.confirm_staging, "Use --confirm-staging only for a dedicated test environment")
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=45.0,
                      follow_redirects=False, trust_env=False) as client:
        health = check(client, "GET", "/health").json()
        require(health.get("status") == "ok" and health.get("database") == "up", "Unhealthy service")
        print("PASS: API and database health")
        check_diagnostics(client, args.gateway)
        print("PASS: anonymous operational diagnostics denied")
        for path in ("/documents", "/contracts", "/chat/sessions", "/observability/health"):
            check(client, "GET", API + path, 401)
        user, uid = login(client, "LM_SMOKE_USER", "user")
        other, oid = login(client, "LM_SMOKE_OTHER", "user")
        admin, aid = login(client, "LM_SMOKE_ADMIN", "admin")
        require(len({uid, oid, aid}) == 3, "Three distinct staging accounts required")
        for path in ("/review/queue", "/observability/costs", "/audit"):
            check(client, "GET", API + path, 403, headers=user)
        check(client, "GET", "/health/details", 404 if args.gateway else 403, headers=user)
        check(client, "GET", "/metrics", 404 if args.gateway else (401, 404, 503), headers=admin)
        for path in ("/observability/health", "/observability/metrics", "/observability/alerts"):
            check(client, "GET", API + path, headers=admin)
        print("PASS: JWT login and role restrictions")
        if args.preflight_only:
            print("LIVE PREFLIGHT PASSED (no document, analysis or chat created)")
            return
        require(health.get("environment") in {"testing", "test", "development", "staging"},
                "Synthetic write test requires a non-production application environment")

        name = "release-smoke-" + uuid4().hex[:12] + ".txt"
        upload = check(client, "POST", API + "/contracts/upload", 202, headers=user,
                       files={"file": (name, CONTRACT, "text/plain")}).json()
        doc = checked_id(upload.get("document_id"), "document ID")
        print("Synthetic document ID:", doc)
        docpath = API + "/contracts/" + doc
        legacy_docpath = API + "/documents/" + doc
        ready = poll(client, docpath, user, args.timeout, {"uploaded", "processing"})
        require(ready.get("status") == "ready" and (ready.get("chunk_count") or 0) > 0,
                "Document ingestion failed: " + str(ready.get("error_code")))
        legacy = check(client, "GET", legacy_docpath, headers=user).json()
        require(legacy.get("document_id") == doc, "Legacy document alias mismatch")
        require("owner_id" not in ready and "owner_id" not in legacy,
                "Internal document owner exposed")
        listed = check(client, "GET", API + "/contracts", headers=user, params={"limit": 200}).json()
        require(any(item.get("document_id") == doc for item in listed), "Owned document missing from list")
        for outsider in (other, admin):
            for path in (docpath, legacy_docpath):
                check(client, "GET", path, 404, headers=outsider)
                check(client, "DELETE", path, 404, headers=outsider)
            for path in ("/contracts", "/documents"):
                listed = check(client, "GET", API + path, headers=outsider, params={"limit": 200}).json()
                require(all(item["document_id"] != doc for item in listed),
                        "Foreign document appeared in account listing")
            check(client, "POST", docpath + "/analysis", 404, headers=outsider,
                  json={"jurisdiction": "IN", "contract_type": "service_agreement"})
            check(client, "POST", API + "/analysis/jobs", 404, headers=outsider,
                  json={"document_id": doc, "mode": "full_analysis",
                        "jurisdiction": "IN", "contract_type": "service_agreement"})
            check(client, "POST", API + "/chat/ask", 404, headers=outsider,
                  json={"document_id": doc, "question": "What is the notice period?"})
        print("PASS: upload, indexing and role-independent document isolation")

        # Invalid scope must be rejected before background job admission.
        check(client, "POST", API + "/analysis/jobs", 422, headers=user,
              json={"document_id": doc, "mode": "full_analysis"},
              label="Missing rule scope")
        check(client, "POST", docpath + "/analysis", 422, headers=user,
              json={"jurisdiction": "IN"}, label="Missing canonical rule scope")
        print("PASS: missing rule scope rejected before job admission")

        submission = check(client, "POST", docpath + "/analysis", 202, headers=user,
                           json={"jurisdiction": "IN", "contract_type": "service_agreement"}).json()
        require(submission.get("workflow") == "full_analysis", "Unexpected analysis workflow")
        job = checked_id(submission.get("job_id"), "job ID")
        print("Synthetic analysis job ID:", job)
        for outsider in (other, admin):
            for path in ("/analysis/jobs/" + job, "/reports/" + job,
                         "/reports/" + job + "/pdf", "/reports/" + job + "/markdown",
                         "/risks/" + job, "/compliance/" + job):
                check(client, "GET", API + path, 404, headers=outsider)
        result = resolve_job(client, job, user, admin, args.timeout, args.approve_synthetic_review)
        summary = result.get("summary") or {}
        require(summary.get("status") in {"ok", "ok_with_gaps"}, "No verified summary")
        require(bool(summary.get("key_facts")), "No released key facts")
        require(summary.get("risk") is not None, "Risk assessment missing")
        print("PASS: full analysis, released findings and job isolation")
        print("Risk completeness:", summary["risk"].get("complete"),
              "Coverage:", summary["risk"].get("coverage"))
        reportpath = API + "/reports/" + job
        report = check(client, "GET", reportpath, headers=user).json()
        require(report.get("job_id") == job and report.get("status") == "released",
                "Unexpected report identity or release status")
        # Missing assessments are an explicit failure of this synthetic release fixture,
        # not an invitation to fabricate findings or mark incomplete risks complete.
        for endpoint in ("/risks/", "/compliance/"):
            assessment = check(client, "GET", API + endpoint + job, headers=user).json()
            require(assessment.get("document_id") == doc and isinstance(assessment.get("findings"), list),
                    "Assessment identity or structure mismatch")
        pdf = check(client, "GET", reportpath + "/pdf", headers=user)
        require(pdf.headers.get("content-type", "").startswith("application/pdf")
                and pdf.content.startswith(b"%PDF-"), "Invalid PDF response")
        markdown = check(client, "GET", reportpath + "/markdown", headers=user)
        require(markdown.headers.get("content-type", "").startswith("text/markdown")
                and bool(markdown.content.strip()), "Invalid Markdown report")
        print("PASS: JSON, PDF and Markdown report export")

        sessions = []
        for question, doc_id, answer_field in (
            ("What payment is required by this agreement?", doc, "document_answer"),
            ("What is an arbitration agreement under Indian law?", None, "legal_answer"),
        ):
            payload = {"question": question}
            if doc_id:
                payload["document_id"] = doc_id
            chat = check(client, "POST", API + "/chat/ask", 202, headers=user,
                         json=payload).json()
            session = checked_id(chat.get("session_id"), "chat session ID")
            chat_job = checked_id(chat.get("job_id"), "chat job ID")
            sessions.append(session)
            print("Synthetic chat session ID:", session)
            answer = resolve_job(client, chat_job, user, admin, args.timeout,
                                 args.approve_synthetic_review)
            require(bool(answer.get(answer_field)), "Chat answer missing: " + answer_field)
            check(client, "GET", API + "/chat/sessions/" + session, headers=user)
            for outsider in (other, admin):
                check(client, "GET", API + "/chat/sessions/" + session, 404, headers=outsider)
                check(client, "DELETE", API + "/chat/sessions/" + session, 404, headers=outsider)
                check(client, "GET", API + "/analysis/jobs/" + chat_job, 404, headers=outsider)
        print("PASS: document Q&A, legal assistant and session isolation")

        now = datetime.now(timezone.utc)
        valid = {"start": (now - timedelta(minutes=15)).isoformat(), "end": now.isoformat()}
        for path in ("/observability/costs", "/observability/traces",
                     "/observability/history/metrics", "/observability/history/traces", "/audit"):
            check(client, "GET", API + path, headers=admin, params=valid)
            check(client, "GET", API + path, 422, headers=admin,
                  params={"start": valid["end"], "end": valid["start"]})
        print("PASS: analytics endpoints and invalid date-window rejection")
        if args.cleanup:
            for session in sessions:
                check(client, "DELETE", API + "/chat/sessions/" + session, 204, headers=user)
            check(client, "DELETE", docpath, 204, headers=user)
            print("PASS: synthetic document and session cleanup (job/audit retention unchanged)")
        print("LIVE SMOKE PASSED (not a legal-accuracy, load or browser test)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--confirm-staging", action="store_true")
    parser.add_argument("--gateway", action="store_true", help="Require exact Nginx diagnostic blocks")
    parser.add_argument("--preflight-only", action="store_true", help="Verify health, accounts and role boundaries without creating documents/jobs")
    parser.add_argument("--approve-synthetic-review", action="store_true",
                        help="Explicitly permit approval of jobs created by this synthetic test only")
    parser.add_argument("--cleanup", action="store_true", help="Delete created sessions and document after success")
    parser.add_argument("--timeout", type=int, default=600, help="Polling deadline in seconds per job")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.preflight_only and (args.approve_synthetic_review or args.cleanup):
        parser.error("Preflight cannot approve or clean up synthetic records")
    try:
        run(args)
    except (Failure, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        # Avoid response bodies, access tokens, passwords and traceback dumps.
        print("LIVE SMOKE FAILED:", str(exc) if isinstance(exc, Failure) else type(exc).__name__, file=sys.stderr)
        print("Synthetic records may remain; inspect the printed IDs in staging.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
