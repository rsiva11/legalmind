import { apiRequest, getToken } from "./client";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "";

export function submitFullAnalysis(documentId) {
  return apiRequest("/api/v1/analysis/jobs", {
    method: "POST",
    body: JSON.stringify({ document_id: documentId, mode: "full_analysis" }),
  });
}

export function getJobResult(jobId) {
  return apiRequest(`/api/v1/analysis/jobs/${jobId}`);
}

export function getComplianceReport(jobId) {
  return apiRequest(`/api/v1/compliance/${jobId}`);
}

export function getRiskReport(jobId) {
  return apiRequest(`/api/v1/risks/${jobId}`);
}

export async function downloadReportMarkdown(jobId) {
  const token = getToken();
  const res = await fetch(`${BASE_URL}/api/v1/reports/${jobId}/markdown`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new Error(`Download failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `legalmind-report-${jobId}.md`;
  a.click();
  URL.revokeObjectURL(url);
}

export async function downloadReportPdf(jobId) {
  const token = getToken();
  const res = await fetch(`${BASE_URL}/api/v1/reports/${jobId}/pdf`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new Error(`PDF download failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `legalmind-report-${jobId}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}