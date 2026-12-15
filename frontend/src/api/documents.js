
import { apiRequest } from "./client.js";

export const MAX_UPLOAD_BYTES =
  10 * 1024 * 1024;

export const ALLOWED_EXTENSIONS =
  Object.freeze([
    ".pdf",
    ".docx",
    ".txt",
  ]);

const ID_PATTERN = /^[a-f0-9]{32}$/;

function validateDocumentId(documentId) {
  if (
    typeof documentId !== "string" ||
    !ID_PATTERN.test(documentId)
  ) {
    throw new Error(
      "Invalid document ID."
    );
  }

  return documentId;
}

export function validateDocumentFile(file) {
  if (!(file instanceof File)) {
    throw new Error(
      "Please select a contract file."
    );
  }

  const filename =
    file.name.toLowerCase();

  if (
    !ALLOWED_EXTENSIONS.some(
      (extension) =>
        filename.endsWith(extension)
    )
  ) {
    throw new Error(
      "Unsupported file format. Select a PDF, DOCX or TXT file."
    );
  }

  if (file.size === 0) {
    throw new Error(
      "The selected file is empty."
    );
  }

  if (file.size > MAX_UPLOAD_BYTES) {
    throw new Error(
      "The selected file exceeds the 10 MB upload limit."
    );
  }

  return file;
}

export function uploadDocument(file) {
  validateDocumentFile(file);

  const form = new FormData();

  form.append(
    "file",
    file,
    file.name
  );

  return apiRequest(
    "/api/v1/contracts/upload",
    {
      method: "POST",
      body: form,
    }
  );
}

export function listDocuments(limit = 50) {
  if (
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > 200
  ) {
    throw new Error(
      "Invalid document list limit."
    );
  }

  return apiRequest(
    `/api/v1/contracts?limit=${limit}`
  );
}

export function getDocument(documentId) {
  validateDocumentId(documentId);

  return apiRequest(
    `/api/v1/contracts/${documentId}`
  );
}

export function deleteDocument(documentId) {
  validateDocumentId(documentId);

  return apiRequest(
    `/api/v1/contracts/${documentId}`,
    {
      method: "DELETE",
    }
  );
}
