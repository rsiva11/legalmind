import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { File } from "node:buffer";

class Storage {
  #values = new Map();
  getItem(key) { return this.#values.get(key) ?? null; }
  setItem(key, value) { this.#values.set(key, String(value)); }
  removeItem(key) { this.#values.delete(key); }
}
Object.defineProperty(globalThis, "localStorage", { value: new Storage(), configurable: true });
Object.defineProperty(globalThis, "sessionStorage", { value: new Storage(), configurable: true });
Object.defineProperty(globalThis, "File", { value: File, configurable: true });
globalThis.window = new EventTarget();
localStorage.setItem("legalmind_token", "legacy-shared-token");
const client = await import("../src/api/client.js");
const documents = await import("../src/api/documents.js");
const analysis = await import("../src/api/analysis.js");
const chat = await import("../src/api/chat.js");
const governance = await import("../src/api/governance.js");
const auth = await import("../src/api/auth.js");
const DOC = "a".repeat(32), JOB = "b".repeat(32), SESSION = "c".repeat(32);
const TRACE = "d".repeat(32);
const originalFetch = globalThis.fetch;
let requests;
let response;

function json(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status, headers: { "Content-Type": "application/json", ...headers },
  });
}
beforeEach(() => {
  client.setToken("account-a-token");
  requests = [];
  response = () => json({ ok: true });
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return response();
  };
});
afterEach(() => { globalThis.fetch = originalFetch; client.setToken(null); });

test("legacy shared token is not restored", () => {
  assert.equal(localStorage.getItem("legalmind_token"), null);
});
test("JSON request has current JWT, no cache and no redirects", async () => {
  await client.apiRequest("/api/v1/example", {method: "POST", body: JSON.stringify({test: true})});
  const {options} = requests[0];
  assert.equal(options.headers.get("Authorization"), "Bearer account-a-token");
  assert.equal(options.headers.get("Content-Type"), "application/json");
  assert.equal(options.cache, "no-store");
  assert.equal(options.redirect, "error");
});
test("login sends credentials without a stale authorization header", async () => {
  client.setToken(null);
  await auth.loginUser({email: "test@example.invalid", password: "synthetic"});
  assert.equal(requests[0].url, "/api/v1/auth/login");
  assert.equal(requests[0].options.headers.has("Authorization"), false);
});
test("unauthorized current session clears token and trace state", async () => {
  let expired = 0;
  const listener = () => expired++;
  window.addEventListener(client.SESSION_EXPIRED_EVENT, listener);
  try {
    response = () => json({detail: "expired"}, 401, {"X-Trace-Id": TRACE});
    await assert.rejects(client.apiRequest("/api/v1/contracts"), e => e.status === 401);
    assert.equal(client.getToken(), null);
    assert.deepEqual(client.getClientTraceLog(), []);
    assert.equal(expired, 1);
  } finally { window.removeEventListener(client.SESSION_EXPIRED_EVENT, listener); }
});
test("stale response cannot clear or populate a newer session", async () => {
  let resolve;
  response = () => new Promise(r => { resolve = r; });
  const pending = client.apiRequest("/api/v1/contracts");
  client.setToken("account-b-token");
  resolve(json({detail: "expired"}, 401, {"X-Trace-Id": TRACE}));
  await assert.rejects(pending, {name: "AbortError"});
  assert.equal(client.getToken(), "account-b-token");
  assert.deepEqual(client.getClientTraceLog(), []);
});
test("session change during response decoding discards old data", async () => {
  let finish, started;
  const decoding = new Promise(resolve => { started = resolve; });
  response = () => ({ok: true, status: 200, headers: new Headers({"content-type": "application/json", "X-Trace-Id": TRACE}),
    json: () => { started(); return new Promise(resolve => { finish = resolve; }); }});
  const pending = client.apiRequest("/api/v1/contracts");
  await decoding;
  client.setToken("account-b-token");
  finish([{document_id: DOC}]);
  await assert.rejects(pending, {name: "AbortError"});
  assert.deepEqual(client.getClientTraceLog(), []);
});
test("403 and 409 retain the active session and HTTP status", async () => {
  for (const status of [403, 409]) {
    response = () => json({detail: "Restricted"}, status);
    await assert.rejects(client.apiRequest("/api/v1/contracts"), e => e.status === status && e.message === "Restricted");
    assert.equal(client.getToken(), "account-a-token");
  }
});
test("invalid validation response uses readable error", async () => {
  response = () => json({detail: [{msg: "Invalid", input: "private"}]}, 422);
  await assert.rejects(client.apiRequest("/api/v1/contracts"), e => e.status === 422 && !e.message.includes("private") && !e.message.includes("[object Object]"));
});
test("proxy HTML and server details are not displayed", async () => {
  response = () => new Response("<html>private upstream detail</html>", {status: 502, headers: {"Content-Type": "text/html"}});
  await assert.rejects(client.apiRequest("/api/v1/contracts"), e => e.status === 502 && !e.message.includes("private"));
  response = () => json({detail: "private internal error"}, 500);
  await assert.rejects(client.apiRequest("/api/v1/contracts"), e => e.status === 500 && !e.message.includes("private"));
});
test("malformed JSON and unexpected HTML success fail explicitly", async () => {
  response = () => new Response("{invalid", {headers: {"Content-Type": "application/json"}});
  await assert.rejects(client.apiRequest("/api/v1/contracts"), /invalid response/);
  response = () => new Response("<html>SPA fallback</html>", {headers: {"Content-Type": "text/html"}});
  await assert.rejects(client.apiRequest("/api/v1/contracts"), /unexpected response/);
});
test("network failure is readable and cancellation is preserved", async () => {
  response = () => { throw new TypeError("private connection details"); };
  await assert.rejects(client.apiRequest("/api/v1/contracts"), /Unable to reach LegalMind/);
  response = () => { throw new DOMException("Cancelled", "AbortError"); };
  await assert.rejects(client.apiRequest("/api/v1/contracts"), {name: "AbortError"});
});
test("trace log tolerates corrupt values and resets on account change", async () => {
  sessionStorage.setItem("legalmind_client_traces", "{}");
  response = () => json({}, 200, {"X-Trace-Id": TRACE});
  await client.apiRequest("/api/v1/contracts");
  assert.equal(client.getClientTraceLog().length, 1);
  assert.equal(client.getLastTraceId(), TRACE);
  client.setToken("account-b-token");
  assert.equal(client.getLastTraceId(), "");
  assert.deepEqual(client.getClientTraceLog(), []);
});
test("contract upload uses multipart without forcing content type", async () => {
  const file = new File(["synthetic"], "contract.PDF", {type: "application/pdf"});
  await documents.uploadDocument(file);
  assert.equal(requests[0].url, "/api/v1/contracts/upload");
  assert.equal(requests[0].options.method, "POST");
  assert.equal(requests[0].options.headers.has("Content-Type"), false);
  assert.equal(requests[0].options.body.get("file").name, "contract.PDF");
});
test("unsupported, empty and oversized files rejected before fetch", () => {
  for (const file of [new File(["x"], "bad.exe"), new File([], "empty.pdf"), new File([new Uint8Array(documents.MAX_UPLOAD_BYTES + 1)], "large.pdf")]) {
    assert.throws(() => documents.uploadDocument(file));
  }
  assert.equal(requests.length, 0);
});
test("contract IDs and list limits match the backend", async () => {
  assert.throws(() => documents.getDocument("../bad"));
  assert.throws(() => documents.listDocuments(201));
  await documents.listDocuments(200);
  await documents.getDocument(DOC);
  response = () => new Response(null, {status: 204});
  assert.equal(await documents.deleteDocument(DOC), "");
  assert.deepEqual(requests.map(r => r.url), ["/api/v1/contracts?limit=200", "/api/v1/contracts/" + DOC, "/api/v1/contracts/" + DOC]);
});
test("analysis submission uses governed scope and canonical endpoint", async () => {
  assert.throws(() => analysis.submitFullAnalysis(DOC, {jurisdiction: "in"}));
  assert.throws(() => analysis.submitFullAnalysis(DOC, {contractType: "a"}));
  await analysis.submitFullAnalysis(DOC);
  assert.equal(requests[0].url, "/api/v1/contracts/" + DOC + "/analysis");
  assert.deepEqual(JSON.parse(requests[0].options.body), {jurisdiction: "IN", contract_type: "service_agreement"});
});
test("unreleased and invalid PDF downloads fail before touching DOM", async () => {
  response = () => json({}, 409);
  await assert.rejects(analysis.downloadReportPdf(JOB), e => e.status === 409 && /not available for release/.test(e.message));
  response = () => new Response("<html>not a report</html>", {headers: {"Content-Type": "text/html"}});
  await assert.rejects(analysis.downloadReportPdf(JOB), /valid PDF/);
  await assert.rejects(analysis.downloadReportMarkdown(JOB), /valid Markdown/);
});
test("chat request trims question and validates returned identifiers", async () => {
  await assert.rejects(chat.askChat({question: " "}));
  await assert.rejects(chat.askChat({question: "x".repeat(2001)}));
  response = () => json({session_id: SESSION, job_id: JOB});
  await chat.askChat({question: "  Notice period?  ", documentId: DOC});
  assert.deepEqual(JSON.parse(requests[0].options.body), {question: "Notice period?", document_id: DOC});
  response = () => json({session_id: "bad", job_id: JOB});
  await assert.rejects(chat.askChat({question: "Notice period?"}), /returned session ID/);
});
test("chat session mismatches are rejected", async () => {
  response = () => json({session_id: DOC, turns: []});
  await assert.rejects(chat.getChatSession(SESSION), /Unexpected conversation/);
});
test("observability queries use identical explicit time windows", async () => {
  const now = new Date("2026-12-15T10:00:00Z");
  const signal = new AbortController().signal;
  await governance.getObsCosts("15m", now, signal);
  await governance.getObsHistoryMetrics("15m", now, signal);
  await governance.getObsTraceHistory(30, "15m", now, signal);
  for (const request of requests) {
    const params = new URL(request.url, "https://example.invalid").searchParams;
    assert.equal(params.get("start"), "2026-12-15T09:45:00.000Z");
    assert.equal(params.get("end"), now.toISOString());
    assert.equal(request.options.signal, signal);
  }
  assert.equal(new URL(requests[2].url, "https://example.invalid").searchParams.get("limit"), "30");
});
test("human review submits decision and replacement without changing scope", async () => {
  await governance.decideReview(JOB, {decision: "modify", note: "Synthetic", replacement_text: "Revised summary"});
  assert.equal(requests[0].url, "/api/v1/review/" + JOB + "/decision");
  assert.deepEqual(JSON.parse(requests[0].options.body), {decision: "modify", note: "Synthetic", replacement_text: "Revised summary"});
});
