
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Link,
  useSearchParams,
} from "react-router-dom";

import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileSearch,
  FileText,
  FolderOpen,
  Globe2,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Trash2,
  Upload,
  X,
} from "lucide-react";

import {
  getComplianceReport,
  getJobResult,
  getRiskReport,
  submitFullAnalysis,
} from "../api/analysis";

import {
  deleteDocument,
  listDocuments,
} from "../api/documents";

import { useAuth } from "../context/AuthContext";

import ContractAnalysisReport from
  "../components/ContractAnalysisReport";

const ID_PATTERN = /^[a-f0-9]{32}$/;

const POLL_INTERVAL = 3000;
const REVIEW_POLL_INTERVAL = 15000;

const POLL_TIMEOUT = 15 * 60 * 1000;

const SUPPORTED_SCOPES = [
  {
    jurisdiction: "IN",
    jurisdictionLabel: "India",
    contractType: "service_agreement",
    contractLabel: "Service agreement",
  },
];

const STATUS_CONFIG = {
  ready: {
    label: "Ready",
    className: "lm-status-success",
  },
  uploaded: {
    label: "Uploaded",
    className: "lm-status-info",
  },
  processing: {
    label: "Processing",
    className: "lm-status-warning",
  },
  failed: {
    label: "Failed",
    className: "lm-status-danger",
  },
};

function message(error, fallback) {
  return typeof error?.message === "string"
    ? error.message
    : fallback;
}

function readJobs(key) {
  if (!key) return {};

  try {
    const data = JSON.parse(
      localStorage.getItem(key) || "{}"
    );

    if (
      !data ||
      typeof data !== "object" ||
      Array.isArray(data)
    ) {
      return {};
    }

    return Object.fromEntries(
      Object.entries(data).filter(
        ([documentId, jobId]) =>
          ID_PATTERN.test(documentId) &&
          typeof jobId === "string" &&
          ID_PATTERN.test(jobId)
      )
    );
  } catch {
    return {};
  }
}

function saveJobs(key, jobs) {
  if (!key) return;

  try {
    localStorage.setItem(
      key,
      JSON.stringify(jobs)
    );
  } catch {
    // Storage may be disabled by browser policy.
    // The current session remains functional.
  }
}

function StatusBadge({ status }) {
  const config = STATUS_CONFIG[status];

  return (
    <span
      className={
        config?.className ||
        "rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600"
      }
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {config?.label || status || "Unknown"}
    </span>
  );
}

function MetricCard({
  icon: Icon,
  label,
  value,
  color,
  loading,
}) {
  return (
    <div className="lm-card-hover flex items-center gap-4 p-5">
      <div
        className={`grid h-12 w-12 shrink-0 place-items-center rounded-2xl ${color}`}
      >
        <Icon className="h-6 w-6" />
      </div>

      <div>
        {loading ? (
          <div className="lm-skeleton h-8 w-12" />
        ) : (
          <p className="text-3xl font-black tabular-nums">
            {value ?? "—"}
          </p>
        )}

        <p className="mt-1 text-xs font-semibold text-slate-500">
          {label}
        </p>
      </div>
    </div>
  );
}

function AnalysisConfiguration({
  document,
  scopeIndex,
  onScopeChange,
  onSubmit,
  onCancel,
  submitting,
}) {
  const scope = SUPPORTED_SCOPES[scopeIndex];

  return (
    <section className="lm-hero p-6 sm:p-8 animate-page-in">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 lm-grid-pattern"
      />

      <div className="relative z-10">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-orange-400">
              <Sparkles className="h-4 w-4" />
              Analysis configuration
            </p>

            <h2 className="mt-3 text-2xl font-black">
              Configure contract analysis
            </h2>

            <p className="mt-2 break-all text-sm text-zinc-400">
              {document.original_filename}
            </p>
          </div>

          <button
            type="button"
            disabled={submitting}
            onClick={onCancel}
            aria-label="Close analysis configuration"
            className="rounded-xl bg-white/10 p-2 text-white transition-colors hover:bg-white/20"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form
          onSubmit={onSubmit}
          className="mt-6 space-y-5"
          aria-busy={submitting}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="analysis-jurisdiction"
                className="mb-2 block text-xs font-semibold text-zinc-300"
              >
                Jurisdiction
              </label>

              <select
                id="analysis-jurisdiction"
                value={scope.jurisdiction}
                disabled={submitting}
                onChange={(event) => {
                  const index =
                    SUPPORTED_SCOPES.findIndex(
                      (item) =>
                        item.jurisdiction ===
                        event.target.value
                    );

                  if (index >= 0) {
                    onScopeChange(index);
                  }
                }}
                className="w-full rounded-xl border border-white/15 bg-zinc-900 px-4 py-3 text-sm text-white"
              >
                {[
                  ...new Map(
                    SUPPORTED_SCOPES.map(
                      (item) => [
                        item.jurisdiction,
                        item.jurisdictionLabel,
                      ]
                    )
                  ),
                ].map(([code, label]) => (
                  <option key={code} value={code}>
                    {label} ({code})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="analysis-contract-type"
                className="mb-2 block text-xs font-semibold text-zinc-300"
              >
                Contract type
              </label>

              <select
                id="analysis-contract-type"
                value={scope.contractType}
                disabled={submitting}
                onChange={(event) => {
                  const index =
                    SUPPORTED_SCOPES.findIndex(
                      (item) =>
                        item.jurisdiction ===
                          scope.jurisdiction &&
                        item.contractType ===
                          event.target.value
                    );

                  if (index >= 0) {
                    onScopeChange(index);
                  }
                }}
                className="w-full rounded-xl border border-white/15 bg-zinc-900 px-4 py-3 text-sm text-white"
              >
                {SUPPORTED_SCOPES.filter(
                  (item) =>
                    item.jurisdiction ===
                    scope.jurisdiction
                ).map((item) => (
                  <option
                    key={item.contractType}
                    value={item.contractType}
                  >
                    {item.contractLabel}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex items-start gap-3 rounded-xl border border-white/10 bg-white/5 p-4">
            <Globe2 className="mt-0.5 h-5 w-5 shrink-0 text-orange-400" />

            <p className="text-xs leading-6 text-zinc-300">
              Select the scope that matches the
              contract. Analysis requires an available
              rule set for the selected jurisdiction
              and contract type. Flagged findings may
              require human review before release.
            </p>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="lm-btn-primary min-h-12 w-full"
          >
            {submitting ? (
              <>
                <Loader2 className="h-5 w-5 animate-spin" />
                Submitting analysis...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Start multi-agent analysis
                <ArrowRight className="h-4 w-4" />
              </>
            )}
          </button>
        </form>
      </div>
    </section>
  );
}

function DocumentsWorkspace({
  storageKey,
  isAdmin,
}) {
  const [searchParams, setSearchParams] =
    useSearchParams();

  const requestedDocument =
    searchParams.get("document");

  const [documents, setDocuments] =
    useState([]);

  const [jobs, setJobs] = useState(
    () => readJobs(storageKey)
  );

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] =
    useState("all");

  const [loading, setLoading] = useState(true);
  const [available, setAvailable] =
    useState(false);

  const [error, setError] = useState("");

  const [selectedId, setSelectedId] =
    useState("");

  const [scopeIndex, setScopeIndex] =
    useState(0);

  const [activeJobId, setActiveJobId] =
    useState("");

  const [activeDocumentId, setActiveDocumentId] =
    useState("");

  const [result, setResult] = useState(null);
  const [risks, setRisks] = useState(null);
  const [compliance, setCompliance] =
    useState(null);

  const [resultError, setResultError] =
    useState("");

  const [detailError, setDetailError] =
    useState("");

  const [submitting, setSubmitting] =
    useState(false);

  const [deletingId, setDeletingId] =
    useState("");

  const [pollGeneration, setPollGeneration] =
    useState(0);

  const [confirmDelete, setConfirmDelete] =
    useState(null);

  const mounted = useRef(false);
  const listGeneration = useRef(0);
  const mutationLock = useRef(false);

  const reportRef = useRef(null);
  const configurationRef = useRef(null);

  const refreshDocuments = useCallback(
    async () => {
      const generation =
        ++listGeneration.current;

      setLoading(true);
      setError("");

      try {
        const data = await listDocuments(100);

        if (!Array.isArray(data)) {
          throw new Error(
            "Unexpected document list response."
          );
        }

        if (
          mounted.current &&
          generation === listGeneration.current
        ) {
          setDocuments(data);
          setAvailable(true);
        }
      } catch (err) {
        if (
          mounted.current &&
          generation === listGeneration.current
        ) {
          setError(
            message(
              err,
              "Unable to load documents."
            )
          );

          setAvailable(false);
        }
      } finally {
        if (
          mounted.current &&
          generation === listGeneration.current
        ) {
          setLoading(false);
        }
      }
    },
    []
  );

  useEffect(() => {
    mounted.current = true;
    refreshDocuments();

    return () => {
      mounted.current = false;
      listGeneration.current += 1;
    };
  }, [refreshDocuments]);

  useEffect(() => {
    if (
      loading ||
      !available ||
      !requestedDocument
    ) {
      return;
    }

    const target = documents.find(
      (document) =>
        document.document_id ===
        requestedDocument
    );

    if (target?.status === "ready") {
      setSelectedId(target.document_id);
    }

    setSearchParams(
      (previous) => {
        const next =
          new URLSearchParams(previous);

        next.delete("document");

        return next;
      },
      { replace: true }
    );
  }, [
    requestedDocument,
    loading,
    available,
    documents,
    setSearchParams,
  ]);

  useEffect(() => {
    if (selectedId) {
      configurationRef.current?.scrollIntoView({
        behavior: "auto",
        block: "nearest",
      });
    }
  }, [selectedId]);

  useEffect(() => {
    if (activeJobId) {
      reportRef.current?.scrollIntoView({
        behavior: "auto",
        block: "start",
      });
    }
  }, [activeJobId]);

  useEffect(() => {
    if (!activeJobId) return;

    let cancelled = false;
    let timer = null;

    const startedAt = Date.now();

    async function poll() {
      if (cancelled) return;

      if (
        Date.now() - startedAt >
        POLL_TIMEOUT
      ) {
        setResultError(
          "Automatic monitoring has paused. Retry to retrieve the latest job status."
        );

        return;
      }

      try {
        const next =
          await getJobResult(activeJobId);

        if (cancelled) return;

        if (
          next.job_id !== activeJobId ||
          next.workflow !== "full_analysis"
        ) {
          throw new Error(
            "Unexpected analysis response."
          );
        }

        setResult(next);
        setResultError("");

        if (next.status === "released") {
          const [
            riskResponse,
            complianceResponse,
          ] = await Promise.allSettled([
            getRiskReport(activeJobId),
            getComplianceReport(activeJobId),
          ]);

          if (cancelled) return;

          setRisks(
            riskResponse.status === "fulfilled"
              ? riskResponse.value
              : null
          );

          setCompliance(
            complianceResponse.status ===
              "fulfilled"
              ? complianceResponse.value
              : null
          );

          const missing = [];

          if (
            riskResponse.status === "rejected"
          ) {
            missing.push("risk");
          }

          if (
            complianceResponse.status ===
            "rejected"
          ) {
            missing.push("compliance");
          }

          setDetailError(
            missing.length
              ? `Unable to load the ${missing.join(
                  " and "
                )} report.`
              : ""
          );

          return;
        }

        setRisks(null);
        setCompliance(null);
        setDetailError("");

        if (
          next.status === "running" ||
          next.status === "pending_review"
        ) {
          timer = window.setTimeout(
            poll,
            next.status === "pending_review"
              ? REVIEW_POLL_INTERVAL
              : POLL_INTERVAL
          );
        }
      } catch (err) {
        if (!cancelled) {
          setResult(null);
          setRisks(null);
          setCompliance(null);

          setResultError(
            message(
              err,
              "Unable to retrieve analysis."
            )
          );
        }
      }
    }

    poll();

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeJobId, pollGeneration]);

  function openJob(documentId, jobId) {
    if (!ID_PATTERN.test(jobId)) {
      setError("Invalid analysis job ID.");
      return;
    }

    setResult(null);
    setRisks(null);
    setCompliance(null);
    setResultError("");
    setDetailError("");

    setActiveDocumentId(documentId);
    setActiveJobId(jobId);

    setPollGeneration(
      (value) => value + 1
    );
  }

  function closeReport() {
    setActiveJobId("");
    setActiveDocumentId("");
    setResult(null);
    setRisks(null);
    setCompliance(null);
    setResultError("");
    setDetailError("");
  }

  async function handleAnalyze(event) {
    event.preventDefault();

    if (
      mutationLock.current ||
      !available
    ) {
      return;
    }

    const document = documents.find(
      (item) =>
        item.document_id === selectedId
    );

    if (document?.status !== "ready") {
      setError(
        "Select a document that is ready for analysis."
      );

      return;
    }

    const scope = SUPPORTED_SCOPES[scopeIndex];

    if (!scope) {
      setError(
        "Select a valid analysis scope."
      );

      return;
    }

    if (
      jobs[document.document_id] &&
      !window.confirm(
        "A previous analysis is linked to this document. Start a new analysis and replace the saved report link?"
      )
    ) {
      return;
    }

    mutationLock.current = true;

    setSubmitting(true);
    setError("");

    try {
      const submission =
        await submitFullAnalysis(
          document.document_id,
          {
            jurisdiction: scope.jurisdiction,
            contractType: scope.contractType,
          }
        );

      if (
        !ID_PATTERN.test(
          submission?.job_id || ""
        )
      ) {
        throw new Error(
          "The server returned an invalid job ID."
        );
      }

      if (!mounted.current) return;

      const nextJobs = {
        ...jobs,
        [document.document_id]:
          submission.job_id,
      };

      setJobs(nextJobs);
      saveJobs(storageKey, nextJobs);

      setSelectedId("");

      openJob(
        document.document_id,
        submission.job_id
      );
    } catch (err) {
      if (mounted.current) {
        setError(
          message(
            err,
            "Unable to submit analysis."
          )
        );
      }
    } finally {
      mutationLock.current = false;

      if (mounted.current) {
        setSubmitting(false);
      }
    }
  }

  async function handleDelete() {
    if (
      !confirmDelete ||
      mutationLock.current
    ) {
      return;
    }

    const documentId =
      confirmDelete.document_id;

    mutationLock.current = true;

    setDeletingId(documentId);
    setError("");

    try {
      await deleteDocument(documentId);

      if (!mounted.current) return;

      const nextJobs = { ...jobs };

      delete nextJobs[documentId];

      setJobs(nextJobs);
      saveJobs(storageKey, nextJobs);

      setDocuments((previous) =>
        previous.filter(
          (document) =>
            document.document_id !==
            documentId
        )
      );

      if (selectedId === documentId) {
        setSelectedId("");
      }

      if (
        activeDocumentId === documentId
      ) {
        closeReport();
      }

      setConfirmDelete(null);

      await refreshDocuments();
    } catch (err) {
      if (mounted.current) {
        setError(
          message(
            err,
            "Unable to delete document."
          )
        );

        setConfirmDelete(null);
      }
    } finally {
      mutationLock.current = false;

      if (mounted.current) {
        setDeletingId("");
      }
    }
  }

  const busy =
    submitting || Boolean(deletingId);

  const selectedDocument =
    documents.find(
      (document) =>
        document.document_id === selectedId
    );

  const readyCount = documents.filter(
    (document) =>
      document.status === "ready"
  ).length;

  const processingCount = documents.filter(
    (document) =>
      ["uploaded", "processing"].includes(
        document.status
      )
  ).length;

  const failedCount = documents.filter(
    (document) =>
      document.status === "failed"
  ).length;

  const query =
    search.trim().toLowerCase();

  const filteredDocuments =
    documents.filter((document) => {
      const filename =
        document.original_filename || "";

      const matchesSearch =
        filename.toLowerCase().includes(query) ||
        document.document_id.includes(query);

      const matchesStatus =
        statusFilter === "all" ||
        document.status === statusFilter;

      return matchesSearch && matchesStatus;
    });

  function count(value) {
    return available ? value : null;
  }

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Contract intelligence
          </p>

          <h1 className="lm-page-title mt-2">
            Documents &amp; analysis
          </h1>

          <p className="lm-page-description">
            Manage contracts, evaluate risks and
            explore evidence-grounded findings.
          </p>
        </div>

        <Link
          to="/upload"
          className="lm-btn-primary"
        >
          <Upload className="h-4 w-4" />
          Upload contract
        </Link>
      </header>

      <section
        aria-label="Document statistics"
        className="lm-stagger grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <MetricCard
          icon={FileText}
          label="Loaded documents"
          value={count(documents.length)}
          color="bg-orange-50 text-orange-600"
          loading={loading}
        />

        <MetricCard
          icon={CheckCircle2}
          label="Ready for analysis"
          value={count(readyCount)}
          color="bg-emerald-50 text-emerald-600"
          loading={loading}
        />

        <MetricCard
          icon={Clock3}
          label="Processing"
          value={count(processingCount)}
          color="bg-amber-50 text-amber-600"
          loading={loading}
        />

        <MetricCard
          icon={ShieldAlert}
          label="Failed processing"
          value={count(failedCount)}
          color="bg-red-50 text-red-600"
          loading={loading}
        />
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />

          <p className="flex-1 break-words">
            {error}
          </p>

          <button
            type="button"
            aria-label="Dismiss error"
            onClick={() => setError("")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <section className="lm-card overflow-hidden">
        <div className="border-b border-slate-100 p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-extrabold">
                Contract library
              </h2>

              <p className="mt-1 text-xs text-slate-500">
                Showing {filteredDocuments.length} of{" "}
                {documents.length} loaded documents
              </p>
            </div>

            <button
              type="button"
              disabled={loading || busy}
              onClick={refreshDocuments}
              className="lm-btn-secondary"
            >
              <RefreshCw
                className={`h-4 w-4 ${
                  loading ? "animate-spin" : ""
                }`}
              />

              Refresh
            </button>
          </div>

          <div className="mt-5 flex flex-wrap gap-3">
            <div className="relative min-w-[180px] flex-1">
              <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />

              <input
                type="search"
                aria-label="Search contracts"
                value={search}
                onChange={(event) =>
                  setSearch(event.target.value)
                }
                placeholder="Search by filename or document ID..."
                className="lm-input pl-11"
              />
            </div>

            <select
              aria-label="Filter document status"
              value={statusFilter}
              onChange={(event) =>
                setStatusFilter(event.target.value)
              }
              className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm"
            >
              <option value="all">
                All statuses
              </option>

              {Object.entries(
                STATUS_CONFIG
              ).map(([value, config]) => (
                <option
                  key={value}
                  value={value}
                >
                  {config.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <div className="space-y-4 p-6">
            {Array.from(
              { length: 4 },
              (_, index) => (
                <div
                  key={index}
                  className="lm-skeleton h-16"
                />
              )
            )}
          </div>
        ) : !available ? (
          <div className="p-12 text-center text-sm text-slate-500">
            Unable to retrieve documents.
            Refresh to try again.
          </div>
        ) : filteredDocuments.length === 0 ? (
          <div className="px-6 py-16 text-center">
            <div className="mx-auto grid h-20 w-20 place-items-center rounded-3xl bg-orange-50 text-orange-500">
              <FolderOpen className="h-9 w-9" />
            </div>

            <h3 className="mt-5 text-lg font-bold">
              {documents.length
                ? "No matching contracts"
                : "Your contract library is empty"}
            </h3>

            <p className="mt-2 text-sm text-slate-500">
              {documents.length
                ? "Try another search or status filter."
                : "Upload a contract to begin legal analysis."}
            </p>

            {!documents.length && (
              <Link
                to="/upload"
                className="lm-btn-primary mt-6"
              >
                <Upload className="h-4 w-4" />
                Upload contract
              </Link>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-left">
              <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-4">
                    Document
                  </th>

                  <th className="px-5 py-4">
                    Status
                  </th>

                  <th className="px-5 py-4">
                    Pages / chunks
                  </th>

                  <th className="px-5 py-4 text-right">
                    Actions
                  </th>
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-100">
                {filteredDocuments.map(
                  (document) => (
                    <tr
                      key={document.document_id}
                      className={`transition-colors ${
                        selectedId ===
                        document.document_id
                          ? "bg-orange-50"
                          : "hover:bg-slate-50"
                      }`}
                    >
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-3">
                          <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-600">
                            <FileText className="h-5 w-5" />
                          </div>

                          <div className="min-w-0">
                            <p
                              title={
                                document.original_filename
                              }
                              className="max-w-[260px] truncate text-sm font-bold"
                            >
                              {document.original_filename ||
                                "Untitled document"}
                            </p>

                            <p className="mt-1 font-mono text-[10px] text-slate-400">
                              {document.document_id}
                            </p>
                          </div>
                        </div>
                      </td>

                      <td className="px-5 py-4">
                        <StatusBadge
                          status={document.status}
                        />
                      </td>

                      <td className="whitespace-nowrap px-5 py-4 text-xs text-slate-500">
                        {document.page_count ?? "—"} pages
                        {" · "}
                        {document.chunk_count ?? "—"} chunks
                      </td>

                      <td className="px-5 py-4">
                        <div className="flex items-center justify-end gap-2">
                          {jobs[
                            document.document_id
                          ] && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                openJob(
                                  document.document_id,
                                  jobs[
                                    document.document_id
                                  ]
                                )
                              }
                              className="lm-btn-secondary whitespace-nowrap"
                            >
                              <FileSearch className="h-4 w-4" />
                              Report
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={
                              busy ||
                              document.status !==
                                "ready"
                            }
                            onClick={() => {
                              setScopeIndex(0);

                              setSelectedId(
                                document.document_id
                              );
                            }}
                            className="lm-btn-primary whitespace-nowrap"
                          >
                            <Play className="h-4 w-4" />
                            Analyze
                          </button>

                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              setConfirmDelete(document)
                            }
                            aria-label={`Delete ${document.original_filename}`}
                            className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-slate-200 text-red-600 transition-colors hover:border-red-200 hover:bg-red-50 disabled:opacity-50"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {selectedDocument && available && (
        <div ref={configurationRef}>
          <AnalysisConfiguration
            document={selectedDocument}
            scopeIndex={scopeIndex}
            onScopeChange={setScopeIndex}
            onSubmit={handleAnalyze}
            onCancel={() => setSelectedId("")}
            submitting={submitting}
          />
        </div>
      )}

      {activeJobId && (
        <div
          ref={reportRef}
          className="scroll-mt-24 space-y-3"
        >
          <div className="flex justify-end">
            <button
              type="button"
              onClick={closeReport}
              className="lm-btn-secondary"
            >
              <X className="h-4 w-4" />
              Close report
            </button>
          </div>

          <ContractAnalysisReport
            key={activeJobId}
            jobId={activeJobId}
            result={result}
            risks={risks}
            compliance={compliance}
            error={resultError}
            detailError={detailError}
            isAdmin={isAdmin}
            onRefresh={() => {
              setResultError("");

              setPollGeneration(
                (value) => value + 1
              );
            }}
          />
        </div>
      )}

      {confirmDelete && (
        <section
          role="alert"
          className="rounded-2xl border border-red-200 bg-red-50 p-6 animate-page-in"
        >
          <div className="flex items-start gap-3">
            <Trash2 className="mt-1 h-6 w-6 shrink-0 text-red-600" />

            <div>
              <h2 className="text-lg font-bold text-red-950">
                Delete contract?
              </h2>

              <p className="mt-2 break-all text-sm font-semibold text-red-900">
                {confirmDelete.original_filename}
              </p>

              <p className="mt-3 text-sm leading-relaxed text-red-800">
                This action removes the document
                and associated data according to
                the server's deletion policy.
                It cannot be undone.
              </p>

              <div className="mt-5 flex flex-wrap gap-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    setConfirmDelete(null)
                  }
                  className="lm-btn-secondary"
                >
                  Cancel
                </button>

                <button
                  type="button"
                  disabled={busy}
                  onClick={handleDelete}
                  className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-5 py-3 text-sm font-bold text-white transition-colors hover:bg-red-700 disabled:opacity-50"
                >
                  {deletingId ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Trash2 className="h-4 w-4" />
                  )}

                  Confirm deletion
                </button>
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

export default function DocumentsPage() {
  const { user } = useAuth();

  const accountId =
    user?.user_id ||
    user?.id ||
    user?.email ||
    "";

  const storageKey = accountId
    ? `legalmind:document-jobs:v2:${encodeURIComponent(
        accountId
      )}`
    : null;

  return (
    <DocumentsWorkspace
      key={storageKey || "session"}
      storageKey={storageKey}
      isAdmin={user?.role === "admin"}
    />
  );
}
