export const BASE_URL = (import.meta.env?.VITE_API_BASE_URL || "").replace(/\/+$/, "");
export const SESSION_EXPIRED_EVENT = "legalmind:session-expired";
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
    const log = JSON.parse(sessionStorage.getItem(TRACE_LOG_KEY) || "[]");
    return Array.isArray(log) ? log.filter(item => item && typeof item === "object").slice(0, 25) : [];
  } catch {
    return [];
  }
}

function recordTrace(path, method, status, traceId) {
  if (typeof traceId !== "string" || !/^[a-f0-9]{32}$/i.test(traceId) || /^0+$/.test(traceId)) return;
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

export function invalidateExpiredSession(version, status) {
  assertCurrentSession(version);
  if (status === 401 && getToken()) {
    setToken(null);
    window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
  }
}

export async function fetchForSession(url, options, version) {
  try {
    const response = await fetch(url, { ...options, cache: "no-store", redirect: "error" });
    assertCurrentSession(version);
    return response;
  } catch (error) {
    assertCurrentSession(version);
    if (error?.name === "AbortError") throw error;
    throw new Error("Unable to reach LegalMind. Check your connection and try again.");
  }
}

function errorMessage(status, data) {
  if (status >= 500) return "LegalMind is temporarily unavailable. Please try again.";
  const detail = data?.detail;
  if (typeof detail === "string" && detail.trim() && detail.length <= 300) {
    return detail.trim();
  }
  if (status === 422) return "Some request fields are invalid. Review your input.";
  if (status === 401) return "Authentication is required. Please sign in again.";
  if (status === 403) return "You do not have permission to perform this action.";
  return `Request failed (${status}).`;
}

export async function apiRequest(path, options = {}) {
  if (typeof path !== "string" || !/^\/(?!\/)/.test(path) || path.includes("\\")) {
    throw new Error("Invalid API path.");
  }
  const version = getSessionVersion();
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  else headers.delete("Authorization");
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetchForSession(`${BASE_URL}${path}`, { ...options, headers }, version);
  const traceId = res.headers.get("X-Trace-Id");
  // Expired responses must not enter the next account's trace log.
  if (res.status === 401 && token) {
    invalidateExpiredSession(version, res.status);
    const error = new Error("Your session has expired. Please sign in again.");
    error.status = 401;
    throw error;
  }
  recordTrace(path, options.method || "GET", res.status, traceId);
  if (res.ok && res.status === 204) return "";

  const contentType = res.headers.get("content-type") || "";
  const isJson = /(?:application\/json|\+json)(?:\s*;|$)/i.test(contentType);
  let data = null;
  if (isJson) {
    try {
      data = await res.json();
    } catch (error) {
      assertCurrentSession(version);
      if (error?.name === "AbortError") throw error;
      if (res.ok) throw new Error("LegalMind returned an invalid response. Please try again.");
    }
  }

  assertCurrentSession(version);
  if (!res.ok) {
    const err = new Error(errorMessage(res.status, data));
    err.status = res.status;
    throw err;
  }
  if (!isJson || data === null) {
    throw new Error("LegalMind returned an unexpected response. Please try again.");
  }
  return data;
}
