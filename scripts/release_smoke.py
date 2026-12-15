"""Live release smoke check. Use only dedicated accounts and a staging database."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import os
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


def poll(client, path, headers, timeout, waiting):
    deadline = time.monotonic() + timeout
    while True:
        body = check(client, "GET", path, headers=headers).json()
        if body.get("status") not in waiting:
            return body
        if time.monotonic() >= deadline:
            raise Failure(f"Polling deadline exceeded: {path}")
        time.sleep(2)


def resolve_job(client, job, user, admin, timeout, approve):
    path = API + "/analysis/jobs/" + job
    result = poll(client, path, user, timeout, {"running"})
    if result.get("status") == "pending_review":
        detail = check(client, "GET", API + "/review/" + job, headers=admin).json()
        require(isinstance(detail, dict), "Review detail is not an object")
        if result.get("workflow") == "full_analysis":
            check(client, "GET", API + "/reports/" + job + "/pdf", 409, headers=user)
        print("PASS: pending human review is accessible to the administrator")
        if not approve:
            raise Failure("Synthetic job awaits manual review: " + job +
                          ". Inspect it and rerun with --approve-synthetic-review only if appropriate.")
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
        check(client, "GET", "/metrics", (401, 404, 503))
        check(client, "GET", "/health/details", (401, 404))
        print("PASS: anonymous operational diagnostics denied")
        check(client, "GET", API + "/documents", 401)
        user, uid = login(client, "LM_SMOKE_USER", "user")
        other, oid = login(client, "LM_SMOKE_OTHER", "user")
        admin, aid = login(client, "LM_SMOKE_ADMIN", "admin")
        require(len({uid, oid, aid}) == 3, "Three distinct staging accounts required")
        for path in ("/review/queue", "/observability/costs", "/audit"):
            check(client, "GET", API + path, 403, headers=user)
        check(client, "GET", "/health/details", (403, 404), headers=user)
        check(client, "GET", "/metrics", (401, 404, 503), headers=admin)
        print("PASS: JWT login and role restrictions")

        name = "release-smoke-" + uuid4().hex[:12] + ".txt"
        upload = check(client, "POST", API + "/documents/upload", 202, headers=user,
                       files={"file": (name, CONTRACT, "text/plain")}).json()
        doc = upload["document_id"]
        print("Synthetic document ID:", doc)
        docpath = API + "/documents/" + doc
        ready = poll(client, docpath, user, args.timeout, {"uploaded", "processing"})
        require(ready.get("status") == "ready" and (ready.get("chunk_count") or 0) > 0,
                "Document ingestion failed: " + str(ready.get("error_code")))
        for outsider in (other, admin):
            check(client, "GET", docpath, 404, headers=outsider)
            check(client, "DELETE", docpath, 404, headers=outsider)
            listed = check(client, "GET", API + "/documents", headers=outsider).json()
            require(all(item["document_id"] != doc for item in listed),
                    "Foreign document appeared in account listing")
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
        print("PASS: missing rule scope rejected before job admission")

        job = check(client, "POST", API + "/analysis/jobs", 202, headers=user,
                    json={"document_id": doc, "mode": "full_analysis",
                          "jurisdiction": "IN", "contract_type": "service_agreement"}).json()["job_id"]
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
        check(client, "GET", reportpath, headers=user)
        pdf = check(client, "GET", reportpath + "/pdf", headers=user)
        require(pdf.headers.get("content-type", "").startswith("application/pdf")
                and pdf.content.startswith(b"%PDF-"), "Invalid PDF response")
        markdown = check(client, "GET", reportpath + "/markdown", headers=user)
        require(bool(markdown.content.strip()), "Empty Markdown report")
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
            session = chat["session_id"]
            sessions.append(session)
            print("Synthetic chat session ID:", session)
            answer = resolve_job(client, chat["job_id"], user, admin, args.timeout,
                                 args.approve_synthetic_review)
            require(bool(answer.get(answer_field)), "Chat answer missing: " + answer_field)
            check(client, "GET", API + "/chat/sessions/" + session, headers=user)
            check(client, "GET", API + "/chat/sessions/" + session, (403, 404), headers=other)
        print("PASS: document Q&A, legal assistant and session isolation")

        now = datetime.now(timezone.utc)
        valid = {"start": (now - timedelta(minutes=15)).isoformat(), "end": now.isoformat()}
        for path in ("/observability/costs", "/observability/traces", "/audit"):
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
    parser.add_argument("--approve-synthetic-review", action="store_true",
                        help="Explicitly permit approval of jobs created by this synthetic test only")
    parser.add_argument("--cleanup", action="store_true", help="Delete created sessions and document after success")
    parser.add_argument("--timeout", type=int, default=600, help="Polling deadline in seconds per job")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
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
