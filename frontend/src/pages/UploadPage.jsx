
import {
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Link,
  useNavigate,
} from "react-router-dom";

import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CloudUpload,
  Database,
  FileCheck2,
  FileText,
  FolderOpen,
  HardDrive,
  Info,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from "lucide-react";

import {
  ALLOWED_EXTENSIONS,
  getDocument,
  uploadDocument,
  validateDocumentFile,
} from "../api/documents";

const POLL_INTERVAL_MS = 2000;
const POLL_TIMEOUT_MS = 10 * 60 * 1000;

const ACTIVE_STATUSES = new Set([
  "uploaded",
  "processing",
]);

const INGESTION_FEATURES = [
  {
    icon: FileText,
    title: "Text extraction",
    description:
      "Extract readable text and document metadata.",
    color: "bg-orange-50 text-orange-600",
  },
  {
    icon: ShieldCheck,
    title: "Guardrail checks",
    description:
      "Screen document inputs before analysis.",
    color: "bg-violet-50 text-violet-600",
  },
  {
    icon: Database,
    title: "Semantic indexing",
    description:
      "Prepare document chunks for evidence retrieval.",
    color: "bg-blue-50 text-blue-600",
  },
  {
    icon: FileCheck2,
    title: "Analysis readiness",
    description:
      "Make successfully processed contracts available for analysis.",
    color: "bg-emerald-50 text-emerald-600",
  },
];

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(
    bytes /
    (1024 * 1024)
  ).toFixed(2)} MB`;
}

function getErrorMessage(error, fallback) {
  return typeof error?.message === "string"
    ? error.message
    : fallback;
}

function WorkflowBanner() {
  const steps = [
    {
      title: "Upload",
      description: "Add your contract",
    },
    {
      title: "Process",
      description: "Extract and index",
    },
    {
      title: "Analyze",
      description: "Run legal intelligence",
    },
  ];

  return (
    <section className="lm-hero p-6 sm:p-8">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 lm-grid-pattern"
      />

      <div className="relative z-10">
        <div className="inline-flex items-center gap-2 rounded-full border border-orange-500/20 bg-orange-500/10 px-3 py-1.5 text-[11px] font-bold text-orange-300">
          <Sparkles className="h-3.5 w-3.5" />
          Contract intelligence
        </div>

        <h2 className="mt-4 text-2xl font-black sm:text-3xl">
          From document to
          <span className="text-[#b8ff5d]">
            {" "}intelligence.
          </span>
        </h2>

        <p className="mt-2 text-sm leading-relaxed text-zinc-400">
          Prepare your contract for evidence-grounded
          legal analysis in three simple steps.
        </p>

        <div className="mt-7 grid gap-3 sm:grid-cols-3">
          {steps.map(
            ({ title, description }, index) => (
              <div
                key={title}
                className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.05] p-4"
              >
                <div
                  className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl text-sm font-black ${
                    index === 0
                      ? "bg-[#b8ff5d] text-black"
                      : "bg-white/10 text-zinc-300"
                  }`}
                >
                  0{index + 1}
                </div>

                <div>
                  <h3 className="text-sm font-bold text-white">
                    {title}
                  </h3>

                  <p className="mt-1 text-[11px] text-zinc-400">
                    {description}
                  </p>
                </div>
              </div>
            )
          )}
        </div>
      </div>
    </section>
  );
}

function IngestionGuide() {
  return (
    <aside className="lm-card p-6">
      <h2 className="text-lg font-extrabold">
        What happens next?
      </h2>

      <p className="mt-2 text-xs leading-relaxed text-slate-500">
        Your contract passes through the document
        ingestion pipeline before analysis.
      </p>

      <div className="lm-stagger mt-6 space-y-5">
        {INGESTION_FEATURES.map(
          ({
            icon: Icon,
            title,
            description,
            color,
          }) => (
            <div
              key={title}
              className="flex items-start gap-3"
            >
              <div
                className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${color}`}
              >
                <Icon className="h-5 w-5" />
              </div>

              <div>
                <h3 className="text-sm font-bold">
                  {title}
                </h3>

                <p className="mt-1 text-xs leading-relaxed text-slate-500">
                  {description}
                </p>
              </div>
            </div>
          )
        )}
      </div>

      <div className="mt-7 rounded-2xl border border-orange-100 bg-orange-50/70 p-4">
        <div className="flex items-center gap-2 text-sm font-bold text-orange-900">
          <Info className="h-4 w-4" />
          Before uploading
        </div>

        <p className="mt-2 text-xs leading-relaxed text-orange-900/80">
          Upload only documents you are authorized
          to process. Avoid unnecessary personal
          information or confidential credentials.
        </p>
      </div>

      <div className="mt-4 flex items-center gap-2 text-xs text-slate-500">
        <HardDrive className="h-4 w-4" />
        Maximum file size: 10 MB
      </div>
    </aside>
  );
}

function ProcessingStatus({
  record,
  pollingError,
  onRetry,
  onReset,
  onAnalyze,
}) {
  const isReady =
    record.status === "ready";

  const isFailed =
    record.status === "failed";

  const isProcessing =
    ACTIVE_STATUSES.has(record.status);

  const currentStage =
    record.status === "uploaded"
      ? 0
      : record.status === "processing"
        ? 1
        : isReady
          ? 2
          : -1;

  const steps = [
    "Uploaded",
    "Processing",
    "Ready for analysis",
  ];

  return (
    <section
      className="lm-card p-5 sm:p-7 animate-page-in"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-orange-50 text-orange-600">
            <FileText className="h-6 w-6" />
          </div>

          <div className="min-w-0">
            <h2 className="break-all text-sm font-bold sm:text-base">
              {record.original_filename ||
                "Uploaded contract"}
            </h2>

            <p className="mt-1 break-all font-mono text-[10px] text-slate-500">
              {record.document_id}
            </p>
          </div>
        </div>

        <span
          className={
            isReady
              ? "lm-status-success"
              : isFailed
                ? "lm-status-danger"
                : "lm-status-info"
          }
        >
          {isReady && (
            <CheckCircle2 className="h-3.5 w-3.5" />
          )}

          {isProcessing && (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          )}

          {isFailed && (
            <AlertCircle className="h-3.5 w-3.5" />
          )}

          {record.status}
        </span>
      </div>

      {!isFailed && (
        <div className="mt-7 grid gap-3 sm:grid-cols-3">
          {steps.map((label, index) => {
            const complete =
              isReady || currentStage > index;

            const active =
              !isReady &&
              currentStage === index;

            return (
              <div
                key={label}
                className={`rounded-2xl border p-4 transition-all duration-300 ${
                  complete
                    ? "border-emerald-200 bg-emerald-50"
                    : active
                      ? "border-orange-200 bg-orange-50"
                      : "border-slate-100 bg-slate-50"
                }`}
              >
                <div
                  className={`grid h-8 w-8 place-items-center rounded-lg ${
                    complete
                      ? "bg-emerald-500 text-white"
                      : active
                        ? "bg-[#b8ff5d] text-black lm-glow-pulse"
                        : "bg-slate-200 text-slate-500"
                  }`}
                >
                  {complete ? (
                    <Check className="h-4 w-4" />
                  ) : active ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <span className="text-xs font-bold">
                      {index + 1}
                    </span>
                  )}
                </div>

                <p className="mt-3 text-xs font-bold text-slate-700">
                  {label}
                </p>
              </div>
            );
          })}
        </div>
      )}

      {isProcessing && !pollingError && (
        <div className="mt-5 rounded-xl bg-slate-50 p-4">
          <div className="flex items-center gap-3">
            <Loader2 className="h-5 w-5 shrink-0 animate-spin text-orange-500" />

            <div>
              <p className="text-sm font-semibold">
                Preparing your contract
              </p>

              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                Waiting for the document ingestion
                pipeline to finish.
              </p>
            </div>
          </div>

          <div
            className="mt-4 h-2 overflow-hidden rounded-full bg-orange-100"
            role="progressbar"
            aria-label="Document processing"
          >
            <div
              className="h-full w-full rounded-full"
              style={{
                background:
                  "linear-gradient(90deg, #d6f7ae 20%, #b8ff5d 50%, #d6f7ae 80%)",
                backgroundSize: "200% 100%",
                animation:
                  "shimmer 1.8s linear infinite",
              }}
            />
          </div>
        </div>
      )}

      {pollingError && (
        <div
          role="alert"
          className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4"
        >
          <p className="text-sm font-semibold text-amber-900">
            Status monitoring paused
          </p>

          <p className="mt-2 text-xs leading-relaxed text-amber-800">
            {pollingError}
          </p>

          <button
            type="button"
            onClick={onRetry}
            className="lm-btn-secondary mt-4"
          >
            <RefreshCw className="h-4 w-4" />
            Resume monitoring
          </button>
        </div>
      )}

      {isReady && (
        <div className="mt-6 space-y-5">
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4">
            <div className="flex items-center gap-2 font-bold text-emerald-800">
              <CheckCircle2 className="h-5 w-5" />
              Contract successfully processed
            </div>

            <p className="mt-2 text-xs leading-relaxed text-emerald-700">
              Your document is available for
              contract analysis.
            </p>
          </div>

          <div className="grid grid-cols-3 gap-3">
            {[
              {
                label: "Pages",
                value: record.page_count,
              },
              {
                label: "Indexed chunks",
                value: record.chunk_count,
              },
              {
                label: "Withheld items",
                value: record.withheld_count,
              },
            ].map(({ label, value }) => (
              <div
                key={label}
                className="rounded-xl border border-slate-200 p-3 text-center"
              >
                <div className="text-2xl font-black tabular-nums">
                  {value ?? "—"}
                </div>

                <div className="mt-1 text-[11px] text-slate-500">
                  {label}
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={onAnalyze}
              className="lm-btn-primary"
            >
              Analyze this contract
              <ArrowRight className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={onReset}
              className="lm-btn-secondary"
            >
              <Upload className="h-4 w-4" />
              Upload another
            </button>
          </div>
        </div>
      )}

      {isFailed && (
        <div
          role="alert"
          className="mt-5 rounded-2xl border border-red-200 bg-red-50 p-4"
        >
          <div className="flex items-center gap-2 font-bold text-red-800">
            <AlertCircle className="h-5 w-5" />
            Document processing failed
          </div>

          <p className="mt-2 break-words text-xs leading-relaxed text-red-700">
            {record.error_message ||
              record.error_code ||
              "The document could not be processed."}
          </p>

          <button
            type="button"
            onClick={onReset}
            className="lm-btn-secondary mt-4"
          >
            Select another file
          </button>
        </div>
      )}

      {!isReady &&
        !isFailed &&
        !isProcessing && (
          <p className="mt-5 text-sm text-slate-500">
            Open the document workspace to inspect
            its current status.
          </p>
        )}
    </section>
  );
}

export default function UploadPage() {
  const navigate = useNavigate();

  const fileInput = useRef(null);
  const uploadLock = useRef(false);
  const mounted = useRef(false);

  const [file, setFile] = useState(null);
  const [record, setRecord] = useState(null);

  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);

  const [error, setError] = useState("");
  const [pollingError, setPollingError] = useState("");

  const [pollGeneration, setPollGeneration] =
    useState(0);

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;
    };
  }, []);

  const documentId = record?.document_id;

  const processing =
    ACTIVE_STATUSES.has(record?.status);

  useEffect(() => {
    if (!documentId || !processing) {
      return;
    }

    let cancelled = false;
    let timer = null;

    const startedAt = Date.now();

    async function poll() {
      if (cancelled) return;

      if (
        Date.now() - startedAt >
        POLL_TIMEOUT_MS
      ) {
        setPollingError(
          "Processing is taking longer than expected. You can resume monitoring or check the document workspace."
        );

        return;
      }

      try {
        const next =
          await getDocument(documentId);

        if (cancelled) return;

        setRecord(next);
        setPollingError("");

        if (
          ACTIVE_STATUSES.has(next.status)
        ) {
          timer = window.setTimeout(
            poll,
            POLL_INTERVAL_MS
          );
        }
      } catch (err) {
        if (!cancelled) {
          setPollingError(
            getErrorMessage(
              err,
              "Unable to retrieve the document status."
            )
          );
        }
      }
    }

    timer = window.setTimeout(
      poll,
      POLL_INTERVAL_MS
    );

    return () => {
      cancelled = true;

      window.clearTimeout(timer);
    };
  }, [
    documentId,
    processing,
    pollGeneration,
  ]);

  function selectFile(selected) {
    if (
      uploadLock.current ||
      record
    ) {
      return;
    }

    setError("");

    try {
      setFile(
        validateDocumentFile(selected)
      );
    } catch (err) {
      setFile(null);

      setError(
        getErrorMessage(
          err,
          "Invalid document."
        )
      );
    }
  }

  function handleDrop(event) {
    event.preventDefault();

    setDragging(false);

    if (
      uploading ||
      record
    ) {
      return;
    }

    const files =
      event.dataTransfer.files;

    if (files.length !== 1) {
      setFile(null);

      setError(
        "Please upload one contract at a time."
      );

      return;
    }

    selectFile(files[0]);
  }

  async function handleUpload(event) {
    event.preventDefault();

    if (
      !file ||
      record ||
      uploadLock.current
    ) {
      return;
    }

    uploadLock.current = true;

    setUploading(true);
    setError("");
    setPollingError("");

    try {
      const uploaded =
        await uploadDocument(file);

      if (mounted.current) {
        setRecord(uploaded);
        setFile(null);
      }
    } catch (err) {
      if (mounted.current) {
        setError(
          getErrorMessage(
            err,
            "The document could not be uploaded."
          )
        );
      }
    } finally {
      uploadLock.current = false;

      if (mounted.current) {
        setUploading(false);
      }
    }
  }

  function resetUpload() {
    if (uploadLock.current) {
      return;
    }

    setFile(null);
    setRecord(null);
    setError("");
    setPollingError("");
    setDragging(false);

    if (fileInput.current) {
      fileInput.current.value = "";
    }
  }

  function analyzeDocument() {
    if (
      !record ||
      record.status !== "ready"
    ) {
      return;
    }

    navigate(
      `/documents?document=${encodeURIComponent(
        record.document_id
      )}`
    );
  }

  return (
    <div className="space-y-7">
      <div>
        <Link
          to="/documents"
          className="mb-5 inline-flex items-center gap-2 text-xs font-semibold text-slate-500 transition-colors hover:text-orange-700"
        >
          <ArrowLeft className="h-4 w-4" />
          Document workspace
        </Link>

        <p className="lm-eyebrow">
          Document workspace
        </p>

        <h1 className="lm-page-title mt-2">
          Upload a contract
        </h1>

        <p className="lm-page-description">
          Add a legal document and prepare it for
          multi-agent contract analysis.
        </p>
      </div>

      <WorkflowBanner />

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1.8fr)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-5">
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
                onClick={() => setError("")}
                aria-label="Dismiss error"
                className="rounded-lg p-1 hover:bg-red-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          )}

          {!record && (
            <form
              onSubmit={handleUpload}
              aria-busy={uploading}
              className="lm-card space-y-5 p-5 sm:p-7"
            >
              <div>
                <h2 className="text-lg font-extrabold">
                  Add your contract
                </h2>

                <p className="mt-1 text-xs text-slate-500">
                  Select one supported legal document.
                </p>
              </div>

              <input
                ref={fileInput}
                type="file"
                accept={
                  ALLOWED_EXTENSIONS.join(",")
                }
                disabled={uploading}
                className="hidden"
                onChange={(event) => {
                  const selected =
                    event.target.files?.[0];

                  if (selected) {
                    selectFile(selected);
                  }

                  event.target.value = "";
                }}
              />

              <div
                onDragOver={(event) => {
                  event.preventDefault();

                  if (!uploading) {
                    setDragging(true);
                  }
                }}
                onDragLeave={(event) => {
                  if (
                    !event.currentTarget.contains(
                      event.relatedTarget
                    )
                  ) {
                    setDragging(false);
                  }
                }}
                onDrop={handleDrop}
                className={`relative rounded-3xl border-2 border-dashed px-5 py-10 text-center transition-all duration-300 sm:py-14 ${
                  dragging
                    ? "scale-[1.01] border-orange-500 bg-orange-100"
                    : "border-orange-200 bg-orange-50/40 hover:border-orange-400 hover:bg-orange-50"
                } ${
                  uploading
                    ? "opacity-60"
                    : ""
                }`}
              >
                <div className="animate-float-slow mx-auto grid h-20 w-20 place-items-center rounded-[26px] bg-gradient-to-br from-orange-100 to-orange-200 text-orange-600 shadow-lg shadow-orange-500/10">
                  <CloudUpload
                    className="h-10 w-10"
                    strokeWidth={1.6}
                  />
                </div>

                <h3 className="mt-7 text-lg font-extrabold text-zinc-950">
                  {dragging
                    ? "Drop your contract here"
                    : "Drag and drop your contract"}
                </h3>

                <p className="mt-2 text-sm text-slate-500">
                  or choose a file from your device
                </p>

                <button
                  type="button"
                  disabled={uploading}
                  onClick={() =>
                    fileInput.current?.click()
                  }
                  className="lm-btn-secondary mt-5"
                >
                  <FolderOpen className="h-4 w-4 text-orange-600" />
                  Browse files
                </button>

                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  {["PDF", "DOCX", "TXT"].map(
                    (format) => (
                      <span
                        key={format}
                        className="rounded-lg border border-orange-200 bg-white px-3 py-1.5 text-[11px] font-bold text-orange-700"
                      >
                        {format}
                      </span>
                    )
                  )}
                </div>

                <p className="mt-3 text-xs text-slate-500">
                  Up to 10 MB per document
                </p>
              </div>

              {file && (
                <div className="lm-animate-scale flex items-center gap-4 rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
                  <div className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-white text-emerald-600 shadow-sm">
                    <FileCheck2 className="h-6 w-6" />
                  </div>

                  <div className="min-w-0 flex-1">
                    <p
                      title={file.name}
                      className="truncate text-sm font-bold"
                    >
                      {file.name}
                    </p>

                    <p className="mt-1 text-xs text-slate-500">
                      {formatFileSize(file.size)}
                      {" · "}
                      Ready to upload
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={uploading}
                    onClick={() => setFile(null)}
                    aria-label="Remove selected file"
                    className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>
              )}

              <button
                type="submit"
                disabled={!file || uploading}
                className="lm-btn-primary min-h-12 w-full"
              >
                {uploading ? (
                  <>
                    <Loader2 className="h-5 w-5 animate-spin" />
                    Uploading contract...
                  </>
                ) : (
                  <>
                    <Upload className="h-5 w-5" />
                    Upload &amp; process contract
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>

              <p className="text-center text-[11px] leading-relaxed text-slate-500">
                Files must pass server-side validation
                before they can be processed.
              </p>
            </form>
          )}

          {record && (
            <ProcessingStatus
              record={record}
              pollingError={pollingError}
              onRetry={() => {
                setPollingError("");

                setPollGeneration(
                  (value) => value + 1
                );
              }}
              onReset={resetUpload}
              onAnalyze={analyzeDocument}
            />
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4">
            <div className="flex items-center gap-3">
              <FolderOpen className="h-5 w-5 text-orange-600" />

              <div>
                <p className="text-sm font-semibold">
                  Existing contracts
                </p>

                <p className="mt-1 text-xs text-slate-500">
                  Manage previously uploaded documents.
                </p>
              </div>
            </div>

            <Link
              to="/documents"
              className="inline-flex items-center gap-2 text-xs font-bold text-orange-700 hover:underline"
            >
              View documents
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>

        <IngestionGuide />
      </div>
    </div>
  );
}
