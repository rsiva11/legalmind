import { apiRequest } from "./client";

export function uploadDocument(file) {
  const form = new FormData();
  form.append("file", file);
  return apiRequest("/api/v1/documents/upload", {
    method: "POST",
    body: form,
  });
}

export function listDocuments(limit = 50) {
  return apiRequest(`/api/v1/documents?limit=${limit}`);
}

export function getDocument(documentId) {
  return apiRequest(`/api/v1/documents/${documentId}`);
}

export function deleteDocument(documentId) {
  return apiRequest(`/api/v1/documents/${documentId}`, {
    method: "DELETE",
  });
}