
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import { Link } from "react-router-dom";

import {
  Activity,
  AlertCircle,
  ArrowRight,
  ArrowUpRight,
  BrainCircuit,
  CheckCircle2,
  Clock3,
  FileCheck2,
  FileSearch,
  FileText,
  Loader2,
  MessageSquare,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";

import { listDocuments } from "../api/documents";
import { getReviewQueue } from "../api/governance";
import { useAuth } from "../context/AuthContext";

const STATUS_STYLES = {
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

function StatusBadge({ status }) {
  const config = STATUS_STYLES[status] || {
    label: status || "Unknown",
    className:
      "inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600",
  };

  return (
    <span className={config.className}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {config.label}
    </span>
  );
}

function MetricCard({
  label,
  value,
  icon: Icon,
  color,
  description,
  loading,
}) {
  return (
    <article className="lm-card-hover group relative overflow-hidden p-5 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div
          className={`grid h-12 w-12 place-items-center rounded-2xl transition-transform duration-300 group-hover:scale-110 ${color}`}
        >
          <Icon className="h-6 w-6" />
        </div>

        <Activity className="h-4 w-4 text-slate-300" />
      </div>

      <div className="mt-5">
        {loading ? (
          <div className="lm-skeleton h-10 w-16" />
        ) : (
          <div className="text-4xl font-black tabular-nums tracking-tight text-zinc-950">
            {value ?? "—"}
          </div>
        )}

        <h2 className="mt-2 text-sm font-bold text-slate-700">
          {label}
        </h2>

        <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
          {description}
        </p>
      </div>
    </article>
  );
}

function QuickAction({
  to,
  icon: Icon,
  title,
  description,
  color,
}) {
  return (
    <Link
      to={to}
      className="lm-card-hover group flex items-start gap-4 p-5"
    >
      <div
        className={`grid h-12 w-12 shrink-0 place-items-center rounded-2xl ${color}`}
      >
        <Icon className="h-6 w-6" />
      </div>

      <div className="min-w-0 flex-1">
        <h3 className="text-sm font-bold text-zinc-950">
          {title}
        </h3>

        <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
          {description}
        </p>
      </div>

      <ArrowUpRight className="h-4 w-4 shrink-0 text-slate-400 transition-all group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-orange-600" />
    </Link>
  );
}

function Hero({ isAdmin }) {
  return (
    <section className="lm-hero lm-dashboard-hero min-h-[260px] p-6 sm:p-8 xl:p-10">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 lm-grid-pattern"
      />

      <div className="lm-dashboard-hero-content relative z-10 max-w-2xl min-w-0">
        <div className="inline-flex items-center gap-2 rounded-full border border-orange-500/20 bg-orange-500/10 px-3 py-1.5 text-[11px] font-bold text-orange-300">
          <Sparkles className="h-3.5 w-3.5" />
          AI-powered legal workspace
        </div>

        <h2 className="mt-5 text-3xl font-extrabold leading-tight break-words sm:text-4xl">
          Understand contracts.
          <span className="block text-[#b8ff5d]">
            Make informed decisions.
          </span>
        </h2>

        <p className="mt-4 max-w-lg text-sm leading-7 text-zinc-400">
          {isAdmin
            ? "Explore your contracts, identify obligations and risks, and review flagged analyses before release."
            : "Upload a contract to understand its key terms, obligations and potential risks in plain English. Ask questions and explore the supporting evidence."}
        </p>

        <div className="mt-7 flex flex-wrap gap-3">
          <Link
            to="/upload"
            className="lm-btn-primary"
          >
            <Upload className="h-4 w-4" />
            Upload contract
          </Link>

          <Link
            to="/chat"
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/10 px-5 py-3 text-sm font-semibold text-white transition-all hover:bg-white/20"
          >
            <MessageSquare className="h-4 w-4" />
            Legal assistant
          </Link>
        </div>
      </div>

      <div
        aria-hidden="true"
        className="lm-dashboard-art pointer-events-none absolute right-8 top-1/2 h-60 w-60 -translate-y-1/2 place-items-center"
      >
        <div className="absolute inset-0 rounded-full border border-orange-500/10" />

        <div className="absolute inset-5 rounded-full border border-orange-500/20" />

        <div className="absolute inset-10 rounded-full border border-orange-500/30" />

        <div className="absolute inset-16 rounded-full bg-orange-500/10 blur-2xl" />

        <div className="animate-float-slow grid h-28 w-28 place-items-center rounded-[32px] border border-orange-400/50 bg-gradient-to-br from-orange-400 to-[#b8ff5d] text-black shadow-2xl shadow-orange-500/30">
          <Scale className="h-14 w-14" strokeWidth={1.6} />
        </div>

        <div className="absolute right-1 top-10 grid h-10 w-10 place-items-center rounded-xl border border-white/10 bg-zinc-900 text-emerald-400">
          <ShieldCheck className="h-5 w-5" />
        </div>

        <div className="absolute bottom-7 left-2 grid h-10 w-10 place-items-center rounded-xl border border-white/10 bg-zinc-900 text-violet-400">
          <BrainCircuit className="h-5 w-5" />
        </div>
      </div>
    </section>
  );
}

function ReadinessChart({
  total,
  ready,
  processing,
  failed,
  loading,
  available,
}) {
  const other = Math.max(
    0,
    total - ready - processing - failed
  );

  const segments = [
    {
      label: "Ready",
      value: ready,
      color: "#10b981",
    },
    {
      label: "Processing",
      value: processing,
      color: "#f59e0b",
    },
    {
      label: "Failed",
      value: failed,
      color: "#ef4444",
    },
    {
      label: "Other",
      value: other,
      color: "#94a3b8",
    },
  ];

  let offset = 0;

  const gradientStops = segments.map(
    ({ value, color }) => {
      const start = offset;

      offset += total
        ? (value / total) * 100
        : 0;

      return `${color} ${start}% ${offset}%`;
    }
  );

  const readyPercentage = total
    ? Math.round((ready / total) * 100)
    : 0;

  const gradient =
    available && total > 0
      ? `conic-gradient(${gradientStops.join(", ")})`
      : "#e2e8f0";

  return (
    <section className="lm-card p-6">
      <div>
        <h2 className="text-base font-extrabold">
          Document readiness
        </h2>

        <p className="mt-1 text-xs text-slate-500">
          Current ingestion status
        </p>
      </div>

      {loading ? (
        <div className="mx-auto my-8 lm-skeleton h-44 w-44 rounded-full" />
      ) : (
        <div
          className="relative mx-auto my-8 grid h-44 w-44 place-items-center rounded-full"
          style={{
            background: gradient,
          }}
          role="img"
          aria-label={
            available
              ? `${readyPercentage}% of documents ready`
              : "Document readiness unavailable"
          }
        >
          <div className="grid h-[136px] w-[136px] place-items-center rounded-full bg-white">
            <div className="text-center">
              <div className="text-3xl font-black tabular-nums">
                {available && total > 0
                  ? `${readyPercentage}%`
                  : "—"}
              </div>

              <div className="mt-1 text-xs text-slate-500">
                Ready
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="space-y-3">
        {segments.map(
          ({ label, value, color }) => (
            <div
              key={label}
              className="flex items-center justify-between text-sm"
            >
              <div className="flex items-center gap-2.5 text-slate-600">
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{
                    backgroundColor: color,
                  }}
                />

                {label}
              </div>

              <span className="font-bold tabular-nums">
                {loading || !available
                  ? "—"
                  : value}
              </span>
            </div>
          )
        )}
      </div>

      <div className="mt-6 rounded-xl bg-slate-50 p-3 text-xs leading-relaxed text-slate-500">
        Ready documents can be submitted for analysis.
        Readiness does not indicate completed legal review.
      </div>
    </section>
  );
}

function RecentDocuments({
  documents,
  loading,
  available,
}) {
  return (
    <section className="lm-card min-w-0 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-5 sm:p-6">
        <div>
          <h2 className="text-base font-extrabold">
            Recent documents
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Your latest available contracts
          </p>
        </div>

        <Link
          to="/documents"
          className="inline-flex items-center gap-1.5 text-xs font-bold text-orange-700 hover:underline"
        >
          View all
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {loading ? (
        <div className="space-y-4 p-6">
          {Array.from(
            { length: 5 },
            (_, index) => (
              <div
                key={index}
                className="lm-skeleton h-14"
              />
            )
          )}
        </div>
      ) : !available ? (
        <div className="p-10 text-center">
          <AlertCircle className="mx-auto h-10 w-10 text-orange-500" />

          <h3 className="mt-4 font-bold">
            Documents unavailable
          </h3>

          <p className="mt-2 text-sm text-slate-500">
            Refresh the dashboard to try again.
          </p>
        </div>
      ) : documents.length === 0 ? (
        <div className="px-6 py-16 text-center">
          <div className="mx-auto grid h-20 w-20 place-items-center rounded-3xl bg-orange-50 text-orange-500">
            <FileText className="h-9 w-9" />
          </div>

          <h3 className="mt-5 text-lg font-bold">
            Your workspace starts here
          </h3>

          <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-slate-500">
            Upload your first contract to begin
            evidence-grounded AI analysis.
          </p>

          <Link
            to="/upload"
            className="lm-btn-primary mt-6"
          >
            <Upload className="h-4 w-4" />
            Upload first contract
          </Link>
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[500px] text-left text-sm">
            <thead className="bg-slate-50 text-[10px] font-bold uppercase tracking-wider text-slate-500">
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
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {documents.slice(0, 5).map(
                (document) => (
                  <tr
                    key={document.document_id}
                    className="transition-colors hover:bg-orange-50/30"
                  >
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-3">
                        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-600">
                          <FileText className="h-5 w-5" />
                        </div>

                        <div
                          title={document.original_filename}
                          className="max-w-[220px] truncate text-sm font-semibold text-slate-800"
                        >
                          {document.original_filename ||
                            "Untitled document"}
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
                  </tr>
                )
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function WorkflowOverview() {
  const stages = [
    {
      title: "Contract extraction",
      description: "Parties, clauses and obligations",
      icon: FileSearch,
      color: "bg-orange-50 text-orange-600",
    },
    {
      title: "Legal research",
      description: "Relevant statutory knowledge",
      icon: BrainCircuit,
      color: "bg-violet-50 text-violet-600",
    },
    {
      title: "Risk & compliance",
      description: "Rule-based evaluation",
      icon: ShieldAlert,
      color: "bg-amber-50 text-amber-600",
    },
    {
      title: "Evidence verification",
      description: "Validate supported findings",
      icon: FileCheck2,
      color: "bg-blue-50 text-blue-600",
    },
    {
      title: "Summary & review",
      description: "Release controls and human oversight",
      icon: ShieldCheck,
      color: "bg-emerald-50 text-emerald-600",
    },
  ];

  return (
    <section className="lm-card p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-extrabold">
            How LegalMind works
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Overview of the analysis process
          </p>
        </div>

        <span className="rounded-full bg-violet-50 px-3 py-1.5 text-[11px] font-bold text-violet-700">
          Multi-agent architecture
        </span>
      </div>

      <div className="lm-stagger mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {stages.map(
          ({
            title,
            description,
            icon: Icon,
            color,
          }, index) => (
            <div
              key={title}
              className="group relative rounded-2xl border border-slate-100 bg-slate-50/70 p-4 transition-all duration-300 hover:border-orange-200 hover:bg-white hover:shadow-md"
            >
              <div className="flex items-center justify-between">
                <div
                  className={`grid h-11 w-11 place-items-center rounded-xl ${color}`}
                >
                  <Icon className="h-5 w-5" />
                </div>

                <span className="text-xs font-bold tabular-nums text-slate-400">
                  0{index + 1}
                </span>
              </div>

              <h3 className="mt-4 text-sm font-bold">
                {title}
              </h3>

              <p className="mt-2 text-xs leading-relaxed text-slate-500">
                {description}
              </p>
            </div>
          )
        )}
      </div>
    </section>
  );
}

export default function DashboardPage() {
  const {
    user,
    isAdmin,
  } = useAuth();

  const [documents, setDocuments] = useState([]);
  const [reviewCount, setReviewCount] = useState(null);

  const [loading, setLoading] = useState(true);
  const [documentsAvailable, setDocumentsAvailable] =
    useState(false);

  const [error, setError] = useState("");
  const [reviewError, setReviewError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(null);

  const requestGeneration = useRef(0);

  const refresh = useCallback(async () => {
    const generation =
      ++requestGeneration.current;

    setLoading(true);
    setError("");
    setReviewError("");

    const requests = [
      listDocuments(),
      isAdmin
        ? getReviewQueue()
        : Promise.resolve(null),
    ];

    const [documentResult, reviewResult] =
      await Promise.allSettled(requests);

    if (
      generation !== requestGeneration.current
    ) {
      return;
    }

    if (
      documentResult.status === "fulfilled" &&
      Array.isArray(documentResult.value)
    ) {
      setDocuments(documentResult.value);
      setDocumentsAvailable(true);
    } else {
      setDocuments([]);
      setDocumentsAvailable(false);

      setError(
        "Document statistics could not be loaded."
      );
    }

    if (isAdmin) {
      if (
        reviewResult.status === "fulfilled" &&
        Array.isArray(reviewResult.value)
      ) {
        setReviewCount(
          reviewResult.value.length
        );
      } else {
        setReviewCount(null);

        setReviewError(
          "Review queue statistics are temporarily unavailable."
        );
      }
    } else {
      setReviewCount(null);
    }

    setUpdatedAt(new Date());
    setLoading(false);
  }, [isAdmin]);

  useEffect(() => {
    refresh();

    return () => {
      requestGeneration.current += 1;
    };
  }, [refresh]);

  const displayName = user?.full_name?.trim() || "there";

  const readyCount = documents.filter(
    (document) => document.status === "ready"
  ).length;

  const processingCount = documents.filter(
    (document) =>
      document.status === "uploaded" ||
      document.status === "processing"
  ).length;

  const failedCount = documents.filter(
    (document) => document.status === "failed"
  ).length;

  function documentMetric(value) {
    return documentsAvailable
      ? value
      : null;
  }

  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0 max-w-full">
          <p className="lm-eyebrow">
            Workspace overview
          </p>

          <h1 className="lm-page-title mt-2 break-words">
            Welcome back, {displayName}.
          </h1>

          <p className="lm-page-description">
            {isAdmin
              ? "Manage your legal workspace, review analyses and oversee account access."
              : "Your workspace for contract analysis, document management and legal assistance."}
          </p>
        </div>

        <div className="flex items-center gap-3">
          {updatedAt && (
            <span className="hidden text-xs text-slate-500 sm:inline">
              Updated{" "}
              {updatedAt.toLocaleTimeString(
                [],
                {
                  hour: "2-digit",
                  minute: "2-digit",
                }
              )}
            </span>
          )}

          <button
            type="button"
            onClick={refresh}
            disabled={loading}
            className="lm-btn-secondary"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <RefreshCw className="h-4 w-4" />
            )}

            Refresh
          </button>
        </div>
      </div>

      <Hero isAdmin={isAdmin} />

      {(error || reviewError) && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />

          <div>
            {error && <p>{error}</p>}
            {reviewError && <p>{reviewError}</p>}
          </div>
        </div>
      )}

      <section
        aria-label="Workspace statistics"
        className="lm-stagger grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <MetricCard
          label="Total documents"
          value={documentMetric(documents.length)}
          icon={FileText}
          color="bg-orange-50 text-orange-600"
          description="Documents in the loaded workspace"
          loading={loading}
        />

        <MetricCard
          label="Ready for analysis"
          value={documentMetric(readyCount)}
          icon={CheckCircle2}
          color="bg-emerald-50 text-emerald-600"
          description="Successfully processed documents"
          loading={loading}
        />

        <MetricCard
          label="Processing"
          value={documentMetric(processingCount)}
          icon={Clock3}
          color="bg-amber-50 text-amber-600"
          description="Uploaded or undergoing ingestion"
          loading={loading}
        />

        <MetricCard
          label={
            isAdmin
              ? "Pending reviews"
              : "Failed processing"
          }
          value={
            isAdmin
              ? reviewCount
              : documentMetric(failedCount)
          }
          icon={
            isAdmin
              ? ShieldCheck
              : ShieldAlert
          }
          color={
            isAdmin
              ? "bg-violet-50 text-violet-600"
              : "bg-red-50 text-red-600"
          }
          description={
            isAdmin
              ? "Items in the loaded review queue"
              : "Documents requiring attention"
          }
          loading={loading}
        />
      </section>

      <section>
        <div className="mb-4">
          <h2 className="text-lg font-extrabold">
            Quick actions
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Continue your legal work
          </p>
        </div>

        <div className="lm-stagger grid gap-4 md:grid-cols-3">
          <QuickAction
            to="/documents"
            icon={FileSearch}
            title="Analyze documents"
            description="Review clauses, risks, compliance and available reports."
            color="bg-orange-50 text-orange-600"
          />

          <QuickAction
            to="/chat"
            icon={MessageSquare}
            title="Legal assistant"
            description="Ask contract questions and explore legal concepts."
            color="bg-blue-50 text-blue-600"
          />

          <QuickAction
            to={isAdmin ? "/review" : "/upload"}
            icon={isAdmin ? ShieldCheck : Upload}
            title={
              isAdmin
                ? "Human review"
                : "Upload a contract"
            }
            description={
              isAdmin
                ? "Inspect flagged results and record review decisions."
                : "Add PDF, DOCX or TXT documents to your workspace."
            }
            color="bg-emerald-50 text-emerald-600"
          />
        </div>
      </section>

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <RecentDocuments
          documents={documents}
          loading={loading}
          available={documentsAvailable}
        />

        <ReadinessChart
          total={documents.length}
          ready={readyCount}
          processing={processingCount}
          failed={failedCount}
          loading={loading}
          available={documentsAvailable}
        />
      </div>

      <WorkflowOverview />

      {isAdmin && (
        <section className="flex flex-wrap items-center justify-between gap-5 rounded-2xl border border-orange-100 bg-gradient-to-r from-orange-50 to-white p-6">
          <div className="flex items-center gap-4">
            <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-black text-orange-400">
              <Activity className="h-6 w-6" />
            </div>

            <div>
              <h2 className="font-extrabold">
                Operational intelligence
              </h2>

              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                Explore system health, execution traces
                and agent diagnostics.
              </p>
            </div>
          </div>

          <Link
            to="/observability"
            className="lm-btn-secondary"
          >
            Open observability
            <ArrowRight className="h-4 w-4" />
          </Link>
        </section>
      )}
    </div>
  );
}
