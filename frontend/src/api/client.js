const BASE_URL = import.meta.env.VITE_API_BASE_URL || "";
const TRACE_LOG_KEY = "legalmind_client_traces";

const TOKEN_KEY = "legalmind_token";
let sessionVersion = 0;

// Do not restore legacy shared browser tokens. Each tab authenticates itself.
localStorage.removeItem(TOKEN_KEY);

export function getToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function getSessionVersion() {
  return sessionVersion;
}

export function assertCurrentSession(version) {
  if (version !== sessionVersion) {
    const error = new Error("Authentication session changed.");
    error.name = "AbortError";
    throw error;
  }
}

export function setToken(token) {
  sessionVersion += 1;
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
  sessionStorage.removeItem(TRACE_LOG_KEY);
  sessionStorage.removeItem("legalmind_last_trace");
}

export function getLastTraceId() {
  return sessionStorage.getItem("legalmind_last_trace") || "";
}

export function getClientTraceLog() {
  try {
    return JSON.parse(sessionStorage.getItem(TRACE_LOG_KEY) || "[]");
  } catch {
    return [];
  }
}

function recordTrace(path, method, status, traceId) {
  if (!traceId) return;
  sessionStorage.setItem("legalmind_last_trace", traceId);
  const log = getClientTraceLog();
  log.unshift({
    trace_id: traceId,
    method: method || "GET",
    path,
    status,
    at: new Date().toISOString(),
  });
  sessionStorage.setItem(TRACE_LOG_KEY, JSON.stringify(log.slice(0, 25)));
  window.dispatchEvent(new CustomEvent("legalmind:trace", { detail: traceId }));
}

export async function apiRequest(path, options = {}) {
  const version = getSessionVersion();
  const token = getToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE_URL}${path}`, { ...options, headers, cache: "no-store" });
  assertCurrentSession(version);
  const traceId = res.headers.get("X-Trace-Id");
  recordTrace(path, options.method || "GET", res.status, traceId);

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await res.json().catch(() => null) : await res.text();

  assertCurrentSession(version);

  if (!res.ok) {
    const message =
      (data && typeof data === "object" && data.detail) ||
      (typeof data === "string" && data) ||
      `Request failed (${res.status})`;
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }

  return data;
}