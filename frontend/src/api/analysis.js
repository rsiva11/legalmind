
import {
  apiRequest,
  getToken,
  getSessionVersion,
  assertCurrentSession,
} from "./client";

const BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || ""
).replace(/\/+$/, "");

const ID_PATTERN = /^[a-f0-9]{32}$/;

function validateId(value, label) {
  if (
    typeof value !== "string" ||
    !ID_PATTERN.test(value)
  ) {
    throw new Error(`Invalid ${label}.`);
  }

  return value;
}

export function submitFullAnalysis(
  documentId,
  {
    jurisdiction = "IN",
    contractType = "service_agreement",
  } = {}
) {
  validateId(documentId, "document ID");

  if (
    typeof jurisdiction !== "string" ||
    !/^[A-Z]{2}$/.test(jurisdiction)
  ) {
    throw new Error(
      "Select a valid jurisdiction."
    );
  }

  if (
    typeof contractType !== "string" ||
    !/^[a-z][a-z0-9_]{0,63}$/.test(contractType)
  ) {
    throw new Error(
      "Select a valid contract type."
    );
  }

  return apiRequest(
    "/api/v1/analysis/jobs",
    {
      method: "POST",
      body: JSON.stringify({
        document_id: documentId,
        mode: "full_analysis",
        jurisdiction,
        contract_type: contractType,
      }),
    }
  );
}

export function getJobResult(jobId) {
  validateId(jobId, "job ID");

  return apiRequest(
    `/api/v1/analysis/jobs/${jobId}`
  );
}

export function getComplianceReport(jobId) {
  validateId(jobId, "job ID");

  return apiRequest(
    `/api/v1/compliance/${jobId}`
  );
}

export function getRiskReport(jobId) {
  validateId(jobId, "job ID");

  return apiRequest(
    `/api/v1/risks/${jobId}`
  );
}

async function downloadReport(
  jobId,
  format
) {
  validateId(jobId, "job ID");

  const version = getSessionVersion();
  const token = getToken();

  if (!token) {
    throw new Error(
      "Your session has expired. Please sign in again."
    );
  }

  const response = await fetch(
    `${BASE_URL}/api/v1/reports/${jobId}/${format}`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept:
          format === "pdf"
            ? "application/pdf"
            : "text/markdown",
      },
      cache: "no-store",
      redirect: "error",
    }
  );

  assertCurrentSession(version);

  if (!response.ok) {
    const messages = {
      401: "Your session has expired. Please sign in again.",
      403: "You do not have permission to download this report.",
      404: "The requested report was not found.",
      409: "The report is not available for release yet.",
      422: "The report could not be generated.",
    };

    throw new Error(
      messages[response.status] ||
        `Report download failed (${response.status}).`
    );
  }

  const contentType =
    response.headers.get("content-type") || "";

  if (
    format === "pdf" &&
    !contentType.includes("application/pdf")
  ) {
    throw new Error(
      "The server did not return a valid PDF response."
    );
  }

  const blob = await response.blob();
  assertCurrentSession(version);

  if (!blob.size) {
    throw new Error(
      "The generated report is empty."
    );
  }

  const extension =
    format === "markdown"
      ? "md"
      : "pdf";

  const url = URL.createObjectURL(blob);

  const anchor =
    document.createElement("a");

  anchor.href = url;

  anchor.download =
    `legalmind-report-${jobId}.${extension}`;

  anchor.style.display = "none";

  try {
    document.body.appendChild(anchor);
    anchor.click();
  } finally {
    anchor.remove();

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      10000
    );
  }
}

export function downloadReportMarkdown(jobId) {
  return downloadReport(
    jobId,
    "markdown"
  );
}

export function downloadReportPdf(jobId) {
  return downloadReport(
    jobId,
    "pdf"
  );
}
