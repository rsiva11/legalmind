import { apiRequest } from "./client";

export function askChat({ question, documentId, sessionId }) {
  const payload = { question };
  if (documentId) payload.document_id = documentId;
  if (sessionId) payload.session_id = sessionId;

  return apiRequest("/api/v1/chat/ask", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listChatSessions(limit = 50) {
  return apiRequest(`/api/v1/chat/sessions?limit=${limit}`);
}

export function getChatSession(sessionId) {
  return apiRequest(`/api/v1/chat/sessions/${sessionId}`);
}
export function deleteChatSession(sessionId) {
  return apiRequest(`/api/v1/chat/sessions/${sessionId}`, {
    method: "DELETE",
  });
}