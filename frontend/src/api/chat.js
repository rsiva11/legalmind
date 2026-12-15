
import { apiRequest } from "./client.js";

const ID_PATTERN = /^[a-f0-9]{32}$/;

export const MAX_QUESTION_LENGTH = 2000;

function validateId(value, label) {
  if (
    typeof value !== "string" ||
    !ID_PATTERN.test(value)
  ) {
    throw new Error(`Invalid ${label}.`);
  }

  return value;
}

export async function askChat({
  question,
  documentId = null,
  sessionId = null,
}) {
  if (typeof question !== "string") {
    throw new Error("Question must be text.");
  }

  const text = question.trim();

  if (
    !text ||
    text.length > MAX_QUESTION_LENGTH
  ) {
    throw new Error(
      `Enter a question between 1 and ${MAX_QUESTION_LENGTH} characters.`
    );
  }

  const payload = {
    question: text,
  };

  if (documentId !== null) {
    payload.document_id = validateId(
      documentId,
      "document ID"
    );
  }

  if (sessionId !== null) {
    payload.session_id = validateId(
      sessionId,
      "session ID"
    );
  }

  const response = await apiRequest(
    "/api/v1/chat/ask",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );

  validateId(
    response?.session_id,
    "returned session ID"
  );

  validateId(
    response?.job_id,
    "returned job ID"
  );

  return response;
}

export async function listChatSessions(limit = 50) {
  if (
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > 200
  ) {
    throw new Error("Invalid conversation limit.");
  }

  const response = await apiRequest(
    `/api/v1/chat/sessions?limit=${limit}`,
    {
      cache: "no-store",
    }
  );

  if (!Array.isArray(response)) {
    throw new Error(
      "Unexpected conversation list response."
    );
  }

  return response;
}

export async function getChatSession(sessionId) {
  const id = validateId(
    sessionId,
    "session ID"
  );

  const response = await apiRequest(
    `/api/v1/chat/sessions/${id}`,
    {
      cache: "no-store",
    }
  );

  if (
    response?.session_id !== id ||
    !Array.isArray(response.turns)
  ) {
    throw new Error(
      "Unexpected conversation response."
    );
  }

  return response;
}

export function deleteChatSession(sessionId) {
  const id = validateId(
    sessionId,
    "session ID"
  );

  return apiRequest(
    `/api/v1/chat/sessions/${id}`,
    {
      method: "DELETE",
    }
  );
}
