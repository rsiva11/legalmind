
import { apiRequest } from "./client.js";
import { timeRangeParams } from "../utils/timeRange.js";

// Review management
export const getReviewQueue = () => apiRequest("/api/v1/review/queue");
export const getOverdueReviews = () => apiRequest("/api/v1/review/overdue");

export const escalateOverdueReviews = () =>
  apiRequest("/api/v1/review/escalate-overdue", {
    method: "POST",
  });

export const getReviewDetail = (reviewId) =>
  apiRequest(`/api/v1/review/${reviewId}`);

export function decideReview(reviewId, { decision, note, replacement_text }) {
  const payload = { decision };

  if (note) payload.note = note;
  if (replacement_text) payload.replacement_text = replacement_text;

  return apiRequest(`/api/v1/review/${reviewId}/decision`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function escalateReview(reviewId, code = "manual_escalation") {
  return apiRequest(`/api/v1/review/${reviewId}/escalate`, {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}

// Audit management
export function listAuditEvents(action = "") {
  const q = action ? `?action=${encodeURIComponent(action)}` : "";
  return apiRequest(`/api/v1/audit${q}`);
}

// Observability
export const getObsHealth = (signal) =>
  apiRequest("/api/v1/observability/health", { signal, cache: "no-store" });

export const getObsMetrics = (signal) =>
  apiRequest("/api/v1/observability/metrics", { signal, cache: "no-store" });

export const getObsAlerts = (signal) =>
  apiRequest("/api/v1/observability/alerts", { signal, cache: "no-store" });

export const getObsTrace = () =>
  apiRequest("/api/v1/observability/trace");

export const getObsCosts = (range, now, signal) =>
  apiRequest(`/api/v1/observability/costs${range ? `?${timeRangeParams(range, now)}` : ""}`, { signal, cache: "no-store" });

export const getObsHistoryMetrics = (range, now, signal) =>
  apiRequest(`/api/v1/observability/history/metrics?${timeRangeParams(range, now)}`, { signal, cache: "no-store" });

export const getObsTraceHistory = (limit, range, now, signal) => {
  const params = timeRangeParams(range, now);
  params.set("limit", String(limit));
  return apiRequest(`/api/v1/observability/history/traces?${params}`, { signal, cache: "no-store" });
};

// NEW: List recent OpenTelemetry traces
export const listObsTraces = (limit = 30, range) => {
  const params = range ? timeRangeParams(range) : new URLSearchParams();
  params.set("limit", String(limit));
  return apiRequest(`/api/v1/observability/traces?${params}`);
};

// NEW: Get detailed trace waterfall
export const getObsTraceDetail = (traceId) =>
  apiRequest(`/api/v1/observability/traces/${encodeURIComponent(traceId)}`);

// User management
export const listUsers = () =>
  apiRequest("/api/v1/users");

export function updateUserRole(userId, { role, is_active }) {
  return apiRequest(`/api/v1/users/${userId}/role`, {
    method: "PATCH",
    body: JSON.stringify({ role, is_active }),
  });
}

export const createUser = (payload) => apiRequest("/api/v1/users", {
  method: "POST", body: JSON.stringify(payload),
});
export const resetUserPassword = (userId, password) =>
  apiRequest(`/api/v1/users/${encodeURIComponent(userId)}/reset-password`, {
    method: "POST", body: JSON.stringify({ password }),
  });
export const deleteUser = (userId) => apiRequest(`/api/v1/users/${encodeURIComponent(userId)}`, {
  method: "DELETE",
});
