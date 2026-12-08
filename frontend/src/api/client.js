const BASE_URL = import.meta.env.VITE_API_BASE_URL || "";
const TRACE_LOG_KEY = "legalmind_client_traces";

export function getToken() {
  return localStorage.getItem("legalmind_token");
}

export function setToken(token) {
  if (token) {
    localStorage.setItem("legalmind_token", token);
  } else {
    localStorage.removeItem("legalmind_token");
  }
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
  const token = getToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE_URL}${path}`, { ...options, headers });
  const traceId = res.headers.get("X-Trace-Id");
  recordTrace(path, options.method || "GET", res.status, traceId);

  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await res.json().catch(() => null) : await res.text();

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