import TimeRangeFilter from "../components/TimeRangeFilter";
import { DEFAULT_TIME_RANGE, timeRangeBounds, sameTimeWindow, inTimeWindow, windowLabel } from "../utils/timeRange";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock3,
  Copy,
  Cpu,
  Database,
  Fingerprint,
  Gauge,
  GitBranch,
  Layers3,
  Loader2,
  LockKeyhole,
  Network,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Timer,
  Workflow,
  X,
  XCircle,
  Zap,
} from "lucide-react";

import {
  getClientTraceLog,
  getLastTraceId,
} from "../api/client";

import {
  getObsAlerts,
  getObsHealth,
  getObsMetrics,
  getObsTraceDetail,
  getObsHistoryMetrics,
  getObsTraceHistory,
} from "../api/governance";

import { useAuth } from "../context/AuthContext";

const TRACE_PATTERN = /^[a-f0-9]{32}$/;

const HISTORY_METRICS = [
  ["job_runs", "Terminal jobs", Workflow, "#b8ff5d"],
  ["job_completions", "Completed jobs", CheckCircle2, "#059669"],
  ["job_failures", "Failed jobs", XCircle, "#ef4444"],
  ["job_timeouts", "Timed-out jobs", Clock3, "#d97706"],
  ["job_success_rate", "Job success rate", Gauge, "#059669", "rate"],
  ["total_llm_calls", "Recorded LLM calls", Cpu, "#8b5cf6"],
  ["total_tokens", "Recorded tokens", Database, "#0ea5e9"],
  ["agent_runs", "Recorded workflow steps", Workflow, "#b8ff5d"],
  ["agent_failures", "Failed workflow steps", XCircle, "#ef4444"],
  ["agent_failure_rate", "Step failure rate", Gauge, "#ef4444", "rate"],
  ["job_avg_queue_ms", "Average queue wait", Timer, "#0ea5e9", "duration"],
  ["job_avg_execution_ms", "Average execution", Timer, "#0ea5e9", "duration"],
  ["job_avg_end_to_end_ms", "Average end-to-end", Clock3, "#0ea5e9", "duration"],
];

const METRICS = [
  ["api_requests", "API requests", Activity, "#b8ff5d"],
  ["api_errors", "API errors", AlertCircle, "#ef4444"],
  ["api_error_rate", "API error rate", Gauge, "#ef4444", "rate"],
  ["llm_calls", "LLM requests", Cpu, "#8b5cf6"],
  ["llm_errors", "LLM errors", AlertTriangle, "#ef4444"],
  ["llm_error_rate", "LLM error rate", Gauge, "#ef4444", "rate"],
  ["avg_llm_latency_ms", "Average LLM latency", Timer, "#0ea5e9", "duration"],
  ["total_prompt_tokens", "Input tokens", Database, "#0ea5e9"],
  ["total_completion_tokens", "Output tokens", Zap, "#8b5cf6"],
  ["retrieval_calls", "Retrieval calls", Search, "#14b8a6"],
  ["agent_runs", "Agent executions", Workflow, "#b8ff5d"],
  ["agent_failures", "Agent failures", XCircle, "#ef4444"],
  ["agent_failure_rate", "Agent failure rate", Gauge, "#ef4444", "rate"],
  ["verification_failures", "Verification failures", Fingerprint, "#d97706"],
  ["verification_failure_rate", "Verification failure rate", ShieldCheck, "#d97706", "rate"],
  ["low_retrieval_rate", "Low retrieval rate", Database, "#d97706", "rate"],
  ["job_runs", "Workflows executed", Workflow, "#b8ff5d"],
  ["job_completions", "Completed jobs", CheckCircle2, "#059669"],
  ["job_failures", "Failed jobs", XCircle, "#ef4444"],
  ["job_timeouts", "Timed-out jobs", Clock3, "#d97706"],
  ["job_success_rate", "Job success rate", Gauge, "#059669", "rate"],
  ["job_avg_queue_ms", "Average queue wait", Timer, "#0ea5e9", "duration"],
  ["job_avg_execution_ms", "Average job execution", Timer, "#0ea5e9", "duration"],
  ["job_p95_execution_ms", "P95 job execution", Gauge, "#8b5cf6", "duration"],
  ["job_avg_end_to_end_ms", "Average end-to-end time", Clock3, "#0ea5e9", "duration"],
  ["workflow_runs", "Workflow spans", Network, "#b8ff5d"],
  ["telemetry_named_spans", "Named trace spans", GitBranch, "#059669"],
  ["telemetry_unnamed_spans", "Unnamed trace spans", AlertTriangle, "#d97706"],
  ["telemetry_span_name_rate", "Trace naming coverage", Gauge, "#059669", "rate"],
];

function pretty(value) {
  return String(value ?? "Unknown")
    .replaceAll("_", " ");
}

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function numeric(value) {
  if (
    value === null ||
    value === undefined ||
    value === ""
  ) {
    return null;
  }

  const parsed = Number(value);

  return Number.isFinite(parsed) &&
    parsed >= 0
    ? parsed
    : null;
}

function formatNumber(value) {
  const parsed = numeric(value);

  return parsed === null
    ? "—"
    : parsed.toLocaleString("en-IN");
}

function formatDuration(value) {
  const parsed = numeric(value);

  if (parsed === null) return "—";

  if (parsed < 1000) {
    return `${parsed.toFixed(2)} ms`;
  }

  if (parsed < 60000) {
    return `${(parsed / 1000).toFixed(2)} s`;
  }

  const seconds = Math.floor(parsed / 1000);

  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function formatMetric(value, type) {
  const parsed = numeric(value);

  if (parsed === null) return "—";

  if (type === "rate") {
    return `${(parsed * 100).toFixed(2)}%`;
  }

  if (type === "duration") {
    return formatDuration(parsed);
  }

  return formatNumber(parsed);
}

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString();
}

function normalizeTraceId(value) {
  return String(value ?? "")
    .trim()
    .toLowerCase();
}

function validTraceId(value) {
  return (
    TRACE_PATTERN.test(value) &&
    value !== "0".repeat(32)
  );
}

function errorMessage(error, fallback) {
  return typeof error?.message === "string"
    ? error.message
    : fallback;
}

function spanStatus(span) {
  const status = String(
    span?.status || "UNSET"
  ).toUpperCase();

  if (status === "ERROR") {
    return {
      label: "Error",
      color: "#f87171",
      icon: XCircle,
    };
  }

  if (status === "OK") {
    return {
      label: "OK",
      color: "#34d399",
      icon: CheckCircle2,
    };
  }

  return {
    label: "Unset",
    color: "#a1a1aa",
    icon: Activity,
  };
}

function spanColor(span) {
  if (spanStatus(span).label === "Error") {
    return "#f87171";
  }

  const name = String(
    span?.name || ""
  ).toLowerCase();

  if (
    name.includes("llm") ||
    name.includes("groq")
  ) {
    return "#a78bfa";
  }

  if (
    name.includes("retrieval") ||
    name.includes("database") ||
    name.includes("mongo")
  ) {
    return "#22d3ee";
  }

  if (
    name.includes("verification") ||
    name.includes("guardrail")
  ) {
    return "#34d399";
  }

  if (name.includes("agent")) {
    return "#fbbf24";
  }

  return "#b8ff5d";
}

function buildTraceModel(trace) {
  const raw = asArray(trace?.spans);
  const byId = new Map();
  const duplicateIds = [];
  let invalidCount = 0;

  for (const span of raw) {
    if (
      !span ||
      typeof span.span_id !== "string" ||
      !span.span_id
    ) {
      invalidCount += 1;
      continue;
    }

    if (byId.has(span.span_id)) {
      duplicateIds.push(span.span_id);
      continue;
    }

    byId.set(span.span_id, {
      ...span,
      offset_ms: numeric(span.offset_ms),
      duration_ms: numeric(span.duration_ms),
    });
  }

  const spans = [...byId.values()].sort(
    (left, right) =>
      (left.offset_ms ?? 0) -
      (right.offset_ms ?? 0)
  );

  const children = new Map();
  const roots = [];
  const orphans = [];

  for (const span of spans) {
    const parentId = span.parent_span_id;

    if (!parentId) {
      roots.push(span);
      continue;
    }

    if (!byId.has(parentId)) {
      orphans.push(span);
      continue;
    }

    if (!children.has(parentId)) {
      children.set(parentId, []);
    }

    children.get(parentId).push(span);
  }

  const rows = [];
  const visited = new Set();

  function walk(start, group) {
    const stack = [
      {
        span: start,
        depth: 0,
      },
    ];

    while (stack.length) {
      const entry = stack.pop();
      const id = entry.span.span_id;

      if (visited.has(id)) continue;

      visited.add(id);

      rows.push({
        ...entry,
        group,
      });

      const descendants =
        children.get(id) || [];

      for (
        let index = descendants.length - 1;
        index >= 0;
        index -= 1
      ) {
        stack.push({
          span: descendants[index],
          depth: entry.depth + 1,
        });
      }
    }
  }

  roots.forEach((span) =>
    walk(span, "root")
  );

  orphans.forEach((span) =>
    walk(span, "orphan")
  );

  for (const span of spans) {
    if (!visited.has(span.span_id)) {
      walk(span, "disconnected");
    }
  }

  const duration = spans.reduce(
    (maximum, span) =>
      Math.max(
        maximum,
        (span.offset_ms ?? 0) +
          (span.duration_ms ?? 0)
      ),
    numeric(trace?.duration_ms) ?? 0
  );

  const errors = spans.filter(
    (span) =>
      spanStatus(span).label === "Error"
  );

  const disconnected = rows.some(
    (row) =>
      row.group === "disconnected"
  );

  const connected =
    spans.length > 0 &&
    roots.length === 1 &&
    orphans.length === 0 &&
    !disconnected &&
    invalidCount === 0 &&
    duplicateIds.length === 0 &&
    trace?.hierarchy_connected !== false;

  return {
    spans,
    byId,
    children,
    roots,
    orphans,
    rows,
    duration,
    errors,
    connected,
    disconnected,
    invalidCount,
    duplicateIds,
  };
}

function EmptyState({
  icon: Icon = Workflow,
  title,
  description,
}) {
  return (
    <div className="flex min-h-[200px] flex-col items-center justify-center px-5 py-10 text-center">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-orange-50 text-orange-500">
        <Icon className="h-7 w-7" />
      </div>

      <h3 className="mt-4 text-sm font-extrabold text-zinc-950">
        {title}
      </h3>

      <p className="mt-2 max-w-sm text-xs leading-6 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function CopyButton({ value, dark = false }) {
  const [copied, setCopied] =
    useState(false);

  const [failed, setFailed] =
    useState(false);

  const timer = useRef(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;

    return () => {
      mounted.current = false;
      window.clearTimeout(timer.current);
    };
  }, []);

  async function copy() {
    if (!value) return;

    window.clearTimeout(timer.current);

    try {
      await navigator.clipboard.writeText(
        String(value)
      );

      if (!mounted.current) return;

      setCopied(true);
      setFailed(false);
    } catch {
      if (!mounted.current) return;

      setCopied(false);
      setFailed(true);
    }

    timer.current = window.setTimeout(
      () => {
        setCopied(false);
        setFailed(false);
      },
      1800
    );
  }

  return (
    <button
      type="button"
      disabled={!value}
      onClick={copy}
      aria-label={
        copied
          ? "Copied"
          : failed
            ? "Copy failed"
            : "Copy identifier"
      }
      title={
        copied
          ? "Copied"
          : failed
            ? "Copy unavailable. Select the text manually."
            : "Copy identifier"
      }
      className={`shrink-0 rounded-lg border p-2 transition-colors disabled:opacity-40 ${
        dark
          ? "border-white/10 text-zinc-400 hover:bg-white/10 hover:text-orange-400"
          : "border-slate-200 text-slate-500 hover:bg-orange-50 hover:text-orange-600"
      }`}
    >
      {copied ? (
        <CheckCircle2 className="h-4 w-4 text-emerald-500" />
      ) : failed ? (
        <AlertCircle className="h-4 w-4 text-red-500" />
      ) : (
        <Copy className="h-4 w-4" />
      )}
    </button>
  );
}

function MetricCard({
  label,
  value,
  icon: Icon,
  color,
  loading,
}) {
  return (
    <article className="lm-card-hover relative overflow-hidden p-4 sm:p-5">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-8 -top-8 h-24 w-24 rounded-full opacity-10 blur-2xl"
        style={{
          backgroundColor: color,
        }}
      />

      <div
        className="relative grid h-10 w-10 place-items-center rounded-xl"
        style={{
          backgroundColor: `${color}15`,
          color,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      {loading ? (
        <div className="lm-skeleton mt-4 h-8 w-24" />
      ) : (
        <p className="relative mt-4 break-words text-2xl font-black tracking-tight tabular-nums">
          {value}
        </p>
      )}

      <p className="mt-2 text-xs font-semibold text-slate-500">
        {label}
      </p>
    </article>
  );
}

function ServiceHealth({ health, loading }) {
  const components =
    health?.components &&
    typeof health.components === "object"
      ? Object.entries(health.components)
      : [];

  return (
    <section className="lm-card p-5 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="lm-eyebrow">
            Infrastructure
          </p>

          <h2 className="mt-2 text-lg font-extrabold">
            Service health
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Latest server-reported component health.
          </p>
        </div>

        <Server className="h-6 w-6 text-orange-500" />
      </header>

      {loading ? (
        <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from(
            { length: 4 },
            (_, index) => (
              <div
                key={index}
                className="lm-skeleton h-28"
              />
            )
          )}
        </div>
      ) : !components.length ? (
        <EmptyState
          icon={Server}
          title="Health information unavailable"
          description="No component health information was returned."
        />
      ) : (
        <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {components.map(([name, info]) => {
            const status =
              typeof info === "string"
                ? info
                : info?.status;

            const healthy =
              status === "healthy";

            const unhealthy =
              status === "unhealthy" ||
              status === "down";

            const color = healthy
              ? "#059669"
              : unhealthy
                ? "#dc2626"
                : "#d97706";

            return (
              <article
                key={name}
                className="rounded-2xl border border-slate-200 p-4 transition-colors hover:border-orange-200"
              >
                <div className="flex items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-full"
                    style={{
                      backgroundColor: color,
                      boxShadow:
                        `0 0 10px ${color}40`,
                    }}
                  />

                  <h3 className="break-words text-sm font-extrabold capitalize">
                    {pretty(name)}
                  </h3>
                </div>

                <p
                  className="mt-3 text-xs font-bold capitalize"
                  style={{ color }}
                >
                  {pretty(status)}
                </p>

                {info?.detail && (
                  <p className="mt-2 break-words text-[11px] leading-5 text-slate-500">
                    {String(info.detail)}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

function ActiveAlerts({ alerts, loading }) {
  return (
    <section className="lm-card p-5 sm:p-6">
      <header className="flex items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-amber-50 text-amber-600">
          <AlertTriangle className="h-5 w-5" />
        </div>

        <div>
          <h2 className="text-lg font-extrabold">
            Active alerts
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Runtime threshold and reliability signals
          </p>
        </div>
      </header>

      {loading ? (
        <div className="lm-skeleton mt-5 h-16" />
      ) : alerts === null ? (
        <p className="mt-5 rounded-xl bg-slate-50 p-4 text-xs text-slate-500">
          Alert information unavailable.
        </p>
      ) : alerts.length === 0 ? (
        <div className="mt-5 flex items-center gap-3 rounded-xl border border-emerald-100 bg-emerald-50 p-4 text-sm text-emerald-700">
          <CheckCircle2 className="h-5 w-5 shrink-0" />
          No active alerts reported.
        </div>
      ) : (
        <div className="mt-5 space-y-3">
          {alerts.map((alert, index) => {
            const critical = [
              "critical",
              "error",
            ].includes(alert.severity);

            return (
              <article
                key={`${alert.code}-${index}`}
                className={`rounded-xl border p-4 ${
                  critical
                    ? "border-red-200 bg-red-50 text-red-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                <div className="flex items-start gap-3">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />

                  <div className="min-w-0">
                    <h3 className="break-words text-xs font-extrabold capitalize">
                      {pretty(alert.severity)}
                      {" · "}
                      {pretty(alert.code)}
                    </h3>

                    <p className="mt-2 break-words text-xs leading-6">
                      {alert.message}
                    </p>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

function TraceStatistics({ trace, model }) {
  const values = [
    ["Spans", formatNumber(model.spans.length)],
    ["Duration", formatDuration(model.duration)],
    ["Errors", formatNumber(model.errors.length)],
    ["Root spans", formatNumber(model.roots.length)],
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-black uppercase tracking-widest text-orange-400">
            Distributed trace
          </p>

          <h3 className="mt-2 break-words text-lg font-extrabold text-white">
            {trace.root_name ||
              model.roots[0]?.name ||
              "Request trace"}
          </h3>

          <p className="mt-2 break-all font-mono text-[11px] text-zinc-400">
            {trace.trace_id}
          </p>
        </div>

        <CopyButton
          value={trace.trace_id}
          dark
        />
      </div>

      <div className="flex flex-wrap gap-2">
        <span
          className={`rounded-full px-3 py-1.5 text-[10px] font-bold ${
            model.connected
              ? "bg-emerald-500/10 text-emerald-300"
              : "bg-amber-500/10 text-amber-300"
          }`}
        >
          {model.connected
            ? "Connected hierarchy"
            : "Incomplete hierarchy"}
        </span>

        <span className="rounded-full bg-white/5 px-3 py-1.5 text-[10px] font-bold capitalize text-zinc-300">
          Source: {pretty(trace.source || "memory")}
        </span>

        <span
          className={`rounded-full px-3 py-1.5 text-[10px] font-bold ${
            trace.jaeger_available === true
              ? "bg-emerald-500/10 text-emerald-300"
              : "bg-white/5 text-zinc-400"
          }`}
        >
          {trace.jaeger_available === true
            ? "Jaeger available"
            : trace.jaeger_available === false
              ? "Jaeger unavailable"
              : "Jaeger status unknown"}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {values.map(([label, value]) => (
          <div
            key={label}
            className="rounded-xl border border-white/10 bg-white/[0.04] p-4"
          >
            <p className="break-words text-xl font-black text-white tabular-nums">
              {value}
            </p>

            <p className="mt-1 text-[11px] text-zinc-400">
              {label}
            </p>
          </div>
        ))}
      </div>

      {!model.connected && (
        <div className="rounded-xl border border-amber-500/20 bg-amber-500/10 p-4 text-xs leading-6 text-amber-200">
          The returned spans do not form one
          complete connected hierarchy.
          Missing parents and disconnected
          records are shown separately.

          {model.duplicateIds.length > 0 && (
            <p className="mt-2">
              Duplicate span IDs:{" "}
              {model.duplicateIds.length}
            </p>
          )}

          {model.invalidCount > 0 && (
            <p className="mt-2">
              Invalid span records:{" "}
              {model.invalidCount}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function TraceTree({
  model,
  selectedId,
  onSelect,
}) {
  const [collapsed, setCollapsed] =
    useState(() => new Set());

  const [query, setQuery] =
    useState("");

  const [errorsOnly, setErrorsOnly] =
    useState(false);

  const filter = query.trim().toLowerCase();

  const visibleRows = useMemo(() => {
    const result = [];
    let hiddenDepth = null;

    for (const row of model.rows) {
      if (
        hiddenDepth !== null &&
        row.depth > hiddenDepth &&
        !filter &&
        !errorsOnly
      ) {
        continue;
      }

      hiddenDepth = null;

      const span = row.span;

      const matches =
        !filter ||
        [
          span.name,
          span.span_id,
          span.service_name,
          span.parent_span_id,
        ]
          .join(" ")
          .toLowerCase()
          .includes(filter);

      const isError =
        spanStatus(span).label === "Error";

      if (
        matches &&
        (!errorsOnly || isError)
      ) {
        result.push(row);
      }

      if (
        collapsed.has(span.span_id) &&
        !filter &&
        !errorsOnly
      ) {
        hiddenDepth = row.depth;
      }
    }

    return result;
  }, [
    model,
    collapsed,
    filter,
    errorsOnly,
  ]);

  function toggle(spanId) {
    setCollapsed((previous) => {
      const next = new Set(previous);

      if (next.has(spanId)) {
        next.delete(spanId);
      } else {
        next.add(spanId);
      }

      return next;
    });
  }

  return (
    <section className="min-w-0 rounded-2xl border border-white/10 bg-black/20 p-4">
      <div className="flex items-center gap-3">
        <GitBranch className="h-5 w-5 text-orange-400" />

        <div>
          <h3 className="text-sm font-extrabold text-white">
            Parent-child trace map
          </h3>

          <p className="mt-1 text-[11px] text-zinc-400">
            Expand spans and select a node to inspect.
          </p>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <div className="relative min-w-[150px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />

          <input
            type="search"
            aria-label="Search spans"
            value={query}
            onChange={(event) =>
              setQuery(event.target.value)
            }
            placeholder="Search spans..."
            className="w-full rounded-xl border border-white/10 bg-white/5 py-2.5 pl-9 pr-3 text-xs text-white outline-none focus:border-orange-500"
          />
        </div>

        <button
          type="button"
          aria-pressed={errorsOnly}
          onClick={() =>
            setErrorsOnly((value) => !value)
          }
          className={`rounded-xl border px-3 py-2 text-[11px] font-bold transition-colors ${
            errorsOnly
              ? "border-red-500/40 bg-red-500/10 text-red-300"
              : "border-white/10 text-zinc-400 hover:text-white"
          }`}
        >
          Errors only
        </button>
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() =>
            setCollapsed(new Set())
          }
          className="rounded-lg border border-white/10 px-3 py-2 text-[10px] font-semibold text-zinc-300 hover:bg-white/5"
        >
          Expand all
        </button>

        <button
          type="button"
          onClick={() =>
            setCollapsed(
              new Set(model.children.keys())
            )
          }
          className="rounded-lg border border-white/10 px-3 py-2 text-[10px] font-semibold text-zinc-300 hover:bg-white/5"
        >
          Collapse all
        </button>
      </div>

      <div className="mt-4 max-h-[580px] space-y-2 overflow-auto">
        {!visibleRows.length && (
          <p className="p-5 text-center text-xs text-zinc-400">
            No matching spans.
          </p>
        )}

        {visibleRows.map((row) => {
          const span = row.span;
          const status = spanStatus(span);
          const StatusIcon = status.icon;

          const color = spanColor(span);

          const childCount =
            model.children.get(span.span_id)
              ?.length || 0;

          const isCollapsed =
            collapsed.has(span.span_id);

          const selected =
            selectedId === span.span_id;

          return (
            <div
              key={span.span_id}
              className="relative flex items-stretch gap-1"
              style={{
                marginLeft:
                  `${Math.min(row.depth, 12) * 15}px`,
              }}
            >
              {row.depth > 0 && (
                <span
                  aria-hidden="true"
                  className="absolute -left-2 bottom-1/2 top-0 w-2 rounded-bl-md border-b border-l border-zinc-600"
                />
              )}

              {childCount > 0 ? (
                <button
                  type="button"
                  aria-label={
                    isCollapsed
                      ? "Expand child spans"
                      : "Collapse child spans"
                  }
                  aria-expanded={!isCollapsed}
                  onClick={() =>
                    toggle(span.span_id)
                  }
                  className="grid w-6 shrink-0 place-items-center text-zinc-400 hover:text-orange-400"
                >
                  {isCollapsed ? (
                    <ChevronRight className="h-4 w-4" />
                  ) : (
                    <ChevronDown className="h-4 w-4" />
                  )}
                </button>
              ) : (
                <span className="w-6 shrink-0" />
              )}

              <button
                type="button"
                aria-pressed={selected}
                onClick={() =>
                  onSelect(span.span_id)
                }
                className={`min-w-0 flex-1 rounded-xl border p-3 text-left transition-colors ${
                  selected
                    ? "border-orange-500/60 bg-orange-500/10"
                    : "border-white/10 bg-white/[0.03] hover:border-white/25"
                }`}
              >
                <div className="flex items-start gap-2">
                  <span
                    className="mt-1 h-2 w-2 shrink-0 rounded-full"
                    style={{
                      backgroundColor: color,
                    }}
                  />

                  <span className="min-w-0 flex-1 break-all text-xs font-bold text-white">
                    {span.name || "Unnamed span"}
                  </span>

                  <StatusIcon
                    className="h-3.5 w-3.5 shrink-0"
                    style={{
                      color: status.color,
                    }}
                    aria-label={status.label}
                  />
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-zinc-400">
                  <span>
                    {formatDuration(span.duration_ms)}
                  </span>

                  {childCount > 0 && (
                    <span>
                      · {childCount} children
                    </span>
                  )}

                  <span>
                    · Depth {row.depth}
                  </span>
                </div>

                {row.depth === 0 &&
                  row.group !== "root" && (
                    <p className="mt-2 text-[10px] text-amber-300">
                      {row.group === "orphan"
                        ? "Missing parent span"
                        : "Disconnected or cyclic group"}
                    </p>
                  )}
              </button>
            </div>
          );
        })}
      </div>

      <p className="mt-4 border-t border-white/10 pt-3 text-[10px] leading-5 text-zinc-500">
        Relationships are derived from recorded
        parent_span_id values. No missing
        connections are fabricated.
      </p>
    </section>
  );
}

function SpanInspector({ span, model }) {
  if (!span) {
    return (
      <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
        <p className="text-sm text-zinc-400">
          Select a span to inspect its metadata.
        </p>
      </section>
    );
  }

  const status = spanStatus(span);

  const attributes =
    span.attributes &&
    typeof span.attributes === "object"
      ? Object.entries(span.attributes)
      : [];

  const fields = [
    ["Span ID", span.span_id],
    ["Parent span", span.parent_span_id || "Root"],
    ["Service", span.service_name || "Not reported"],
    ["Start offset", formatDuration(span.offset_ms)],
    ["Duration", formatDuration(span.duration_ms)],
    [
      "Child spans",
      model.children.get(span.span_id)?.length || 0,
    ],
  ];

  return (
    <section className="min-w-0 rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <div className="flex items-center gap-3">
        <Fingerprint className="h-5 w-5 text-violet-400" />

        <h3 className="text-sm font-extrabold text-white">
          Span inspector
        </h3>
      </div>

      <div className="mt-5 rounded-xl border border-white/10 bg-black/20 p-4">
        <p className="break-all text-sm font-bold text-white">
          {span.name || "Unnamed span"}
        </p>

        <p
          className="mt-2 text-xs font-bold"
          style={{
            color: status.color,
          }}
        >
          OpenTelemetry status: {status.label}
        </p>
      </div>

      <dl className="mt-4 divide-y divide-white/10">
        {fields.map(([label, value]) => (
          <div
            key={label}
            className="py-3"
          >
            <dt className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              {label}
            </dt>

            <dd className="mt-1 flex items-center gap-2">
              <span className="min-w-0 flex-1 break-all font-mono text-xs text-zinc-200">
                {value}
              </span>

              {label === "Span ID" && (
                <CopyButton
                  value={value}
                  dark
                />
              )}
            </dd>
          </div>
        ))}
      </dl>

      <h4 className="mt-5 text-xs font-extrabold text-white">
        Recorded span attributes
      </h4>

      {attributes.length === 0 ? (
        <p className="mt-3 text-xs text-zinc-500">
          No attributes were returned.
        </p>
      ) : (
        <div className="mt-3 max-h-[360px] space-y-2 overflow-auto">
          {attributes.map(([key, value]) => (
            <div
              key={key}
              className="rounded-lg border border-white/10 bg-black/20 p-3"
            >
              <p className="break-all font-mono text-[10px] text-orange-300">
                {key}
              </p>

              <p className="mt-2 whitespace-pre-wrap break-all font-mono text-[11px] leading-5 text-zinc-300">
                {typeof value === "object"
                  ? JSON.stringify(value, null, 2)
                  : String(value)}
              </p>
            </div>
          ))}
        </div>
      )}

      <p className="mt-5 text-[10px] leading-5 text-zinc-500">
        UNSET is not an explicit success status.
        Attributes are restricted by the
        backend observability policy.
      </p>
    </section>
  );
}

function TraceWaterfall({
  model,
  selectedId,
  onSelect,
}) {
  const duration = Math.max(
    model.duration,
    0.001
  );

  const ticks = Array.from(
    { length: 5 },
    (_, index) =>
      (duration * index) / 4
  );

  return (
    <section className="rounded-2xl border border-white/10 bg-black/20 p-4 sm:p-5">
      <div className="flex items-center gap-3">
        <Layers3 className="h-5 w-5 text-sky-400" />

        <div>
          <h3 className="text-sm font-extrabold text-white">
            Execution waterfall
          </h3>

          <p className="mt-1 text-[11px] text-zinc-400">
            Span timing relative to the trace start
          </p>
        </div>
      </div>

      <div className="mt-5 overflow-x-auto">
        <div className="min-w-[700px]">
          <div className="grid grid-cols-[220px_minmax(0,1fr)_95px] items-center gap-3 border-b border-white/10 pb-3">
            <span className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
              Operation
            </span>

            <div className="flex justify-between gap-1">
              {ticks.map((tick, index) => (
                <span
                  key={index}
                  className="text-[9px] text-zinc-500 tabular-nums"
                >
                  {formatDuration(tick)}
                </span>
              ))}
            </div>

            <span className="text-right text-[10px] font-bold uppercase tracking-wider text-zinc-500">
              Duration
            </span>
          </div>

          <div className="max-h-[600px] overflow-y-auto">
            {model.rows.map((row) => {
              const span = row.span;

              const offset = span.offset_ms;
              const spanDuration =
                span.duration_ms;

              const validTiming =
                offset !== null &&
                spanDuration !== null;

              const left = validTiming
                ? Math.min(
                    100,
                    (offset / duration) * 100
                  )
                : 0;

              const width = validTiming
                ? Math.min(
                    100 - left,
                    (spanDuration / duration) * 100
                  )
                : 0;

              const color = spanColor(span);

              return (
                <button
                  key={span.span_id}
                  type="button"
                  aria-pressed={
                    selectedId === span.span_id
                  }
                  onClick={() =>
                    onSelect(span.span_id)
                  }
                  className={`grid w-full grid-cols-[220px_minmax(0,1fr)_95px] items-center gap-3 border-b border-white/5 py-3 text-left transition-colors ${
                    selectedId === span.span_id
                      ? "bg-orange-500/10"
                      : "hover:bg-white/[0.04]"
                  }`}
                >
                  <span
                    title={span.name}
                    className="truncate text-xs font-semibold text-zinc-300"
                    style={{
                      paddingLeft:
                        `${Math.min(row.depth, 8) * 10}px`,
                    }}
                  >
                    {span.name || "Unnamed span"}
                  </span>

                  <div className="relative h-5 overflow-hidden rounded bg-white/[0.03]">
                    {[25, 50, 75].map(
                      (position) => (
                        <span
                          key={position}
                          aria-hidden="true"
                          className="absolute inset-y-0 w-px bg-white/10"
                          style={{
                            left: `${position}%`,
                          }}
                        />
                      )
                    )}

                    {validTiming && (
                      <span
                        className="absolute top-1 h-3 rounded-sm"
                        title={`Offset ${formatDuration(offset)}; duration ${formatDuration(spanDuration)}`}
                        style={{
                          left: `${left}%`,
                          width: `${width}%`,
                          minWidth: "1px",
                          backgroundColor: color,
                        }}
                      />
                    )}
                  </div>

                  <span className="text-right text-[11px] font-bold text-zinc-300 tabular-nums">
                    {formatDuration(spanDuration)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <p className="mt-4 text-[10px] leading-5 text-zinc-500">
        Concurrent spans can overlap.
        Very short spans use a one-pixel marker
        for visibility. Missing timing data
        is not replaced with estimated values.
      </p>
    </section>
  );
}

function TraceErrors({ errors, onSelect }) {
  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <h3 className="flex items-center gap-2 text-sm font-extrabold text-white">
        <AlertTriangle className="h-4 w-4 text-red-400" />
        Trace error inspection
      </h3>

      {errors.length === 0 ? (
        <p className="mt-4 text-xs text-zinc-400">
          No spans explicitly marked ERROR
          were returned.
        </p>
      ) : (
        <div className="mt-4 space-y-2">
          {errors.map((span) => (
            <button
              key={span.span_id}
              type="button"
              onClick={() =>
                onSelect(span.span_id)
              }
              className="flex w-full items-start gap-3 rounded-xl border border-red-500/20 bg-red-500/[0.05] p-4 text-left transition-colors hover:bg-red-500/10"
            >
              <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />

              <div className="min-w-0 flex-1">
                <p className="break-all text-xs font-bold text-red-300">
                  {span.name}
                </p>

                <p className="mt-2 break-all text-[11px] text-zinc-400">
                  {span.attributes?.["error.type"] ||
                    "Error type not reported"}
                </p>
              </div>

              <ChevronRight className="h-4 w-4 shrink-0 text-red-400" />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function TraceDetail({ trace }) {
  const model = useMemo(
    () => buildTraceModel(trace),
    [trace]
  );

  const [selectedId, setSelectedId] =
    useState(
      model.roots[0]?.span_id ||
        model.spans[0]?.span_id ||
        ""
    );

  const selected =
    model.byId.get(selectedId);

  return (
    <div className="space-y-5 motion-safe:animate-page-in">
      <TraceStatistics
        trace={trace}
        model={model}
      />

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <TraceTree
          model={model}
          selectedId={selectedId}
          onSelect={setSelectedId}
        />

        <SpanInspector
          span={selected}
          model={model}
        />
      </div>

      <TraceWaterfall
        model={model}
        selectedId={selectedId}
        onSelect={setSelectedId}
      />

      <TraceErrors
        errors={model.errors}
        onSelect={setSelectedId}
      />
    </div>
  );
}

function TraceExplorer({
  trace,
  traceInput,
  onInputChange,
  onSearch,
  searching,
  error,
}) {
  const jaegerBase = String(
    import.meta.env.VITE_JAEGER_UI_URL || ""
  ).trim();

  let jaegerUrl = null;

  if (jaegerBase && trace?.trace_id) {
    try {
      const base = new URL(jaegerBase);

      if (
        ["http:", "https:"].includes(
          base.protocol
        ) &&
        !base.username &&
        !base.password
      ) {
        base.pathname =
          `${base.pathname.replace(/\/+$/, "")}/trace/${encodeURIComponent(trace.trace_id)}`;

        base.search = "";
        base.hash = "";

        jaegerUrl = base.toString();
      }
    } catch {
      jaegerUrl = null;
    }
  }

  return (
    <section
      id="trace-explorer"
      className="relative isolate scroll-mt-24 overflow-hidden rounded-[28px] border border-zinc-800 bg-[#142019] p-5 text-white shadow-xl sm:p-7"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-24 -z-10 h-80 w-80 rounded-full bg-orange-500/10 blur-[100px]"
      />

      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-4">
          <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-[#b8ff5d] text-black">
            <Network className="h-6 w-6" />
          </div>

          <div>
            <p className="text-[10px] font-black uppercase tracking-widest text-orange-400">
              Distributed tracing
            </p>

            <h2 className="mt-2 text-xl font-black">
              Jaeger trace explorer
            </h2>

            <p className="mt-2 text-xs leading-6 text-zinc-400">
              Inspect actual backend spans,
              parent-child relationships,
              execution timing and errors.
            </p>
          </div>
        </div>

        {jaegerUrl && (
          <a
            href={jaegerUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 rounded-xl border border-white/15 px-3 py-2.5 text-xs font-bold text-zinc-200 hover:bg-white/5"
          >
            Open in Jaeger
            <ArrowUpRight className="h-4 w-4" />
          </a>
        )}
      </header>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSearch(traceInput);
        }}
        className="mt-6 flex flex-col gap-3 sm:flex-row"
      >
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />

          <input
            type="text"
            aria-label="Jaeger trace ID"
            value={traceInput}
            onChange={(event) =>
              onInputChange(event.target.value)
            }
            placeholder="Enter a 32-character trace ID"
            autoComplete="off"
            spellCheck={false}
            maxLength={64}
            className="w-full rounded-xl border border-white/15 bg-white/5 py-3.5 pl-11 pr-4 font-mono text-xs text-white outline-none transition-colors placeholder:text-zinc-500 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          />
        </div>

        <button
          type="submit"
          disabled={searching}
          className="flex items-center justify-center gap-2 rounded-xl bg-[#b8ff5d] px-5 py-3.5 text-xs font-extrabold text-black transition-colors hover:bg-orange-500 disabled:opacity-50"
        >
          {searching ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Search className="h-4 w-4" />
          )}

          {searching
            ? "Retrieving trace..."
            : "Find trace"}
        </button>
      </form>

      <button
        type="button"
        disabled={searching}
        onClick={() =>
          onSearch(getLastTraceId())
        }
        className="mt-3 text-xs font-semibold text-orange-400 hover:text-orange-300 disabled:opacity-40"
      >
        Inspect latest browser trace
      </button>

      {error && (
        <div
          role="alert"
          className="mt-5 flex items-start gap-3 rounded-xl border border-red-500/20 bg-red-500/10 p-4 text-xs leading-6 text-red-300"
        >
          <AlertCircle className="mt-1 h-4 w-4 shrink-0" />

          <p>{error}</p>
        </div>
      )}

      <div className="mt-6 border-t border-white/10 pt-6">
        {searching ? (
          <div
            role="status"
            className="flex min-h-[220px] flex-col items-center justify-center"
          >
            <Loader2 className="h-8 w-8 animate-spin text-orange-500" />

            <p className="mt-4 text-sm font-semibold text-zinc-300">
              Retrieving distributed trace
            </p>

            <p className="mt-2 text-xs text-zinc-500">
              Waiting for the observability backend.
            </p>
          </div>
        ) : trace ? (
          <TraceDetail
            key={trace.trace_id}
            trace={trace}
          />
        ) : (
          <div className="flex min-h-[220px] flex-col items-center justify-center text-center">
            <div className="grid h-16 w-16 place-items-center rounded-2xl border border-orange-500/20 bg-orange-500/10 text-orange-400">
              <Workflow className="h-8 w-8" />
            </div>

            <h3 className="mt-5 text-sm font-extrabold">
              No trace selected
            </h3>

            <p className="mt-2 max-w-sm text-xs leading-6 text-zinc-400">
              Search using a trace ID or choose
              a recent backend or browser request.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function RecentTraces({
  traces,
  loading,
  onSelect,
}) {
  return (
    <section className="lm-card min-w-0 overflow-hidden">
      <header className="border-b border-slate-100 p-5">
        <h2 className="flex items-center gap-2 text-lg font-extrabold">
          <Workflow className="h-5 w-5 text-orange-500" />
          Recent backend traces
        </h2>

        <p className="mt-2 text-xs text-slate-500">
          Latest available traces in the selected time range (maximum 30).
        </p>
      </header>

      <div className="max-h-[500px] space-y-2 overflow-auto p-3">
        {loading ? (
          Array.from(
            { length: 4 },
            (_, index) => (
              <div
                key={index}
                className="lm-skeleton h-20"
              />
            )
          )
        ) : traces === null ? (
          <EmptyState
            title="Trace list unavailable"
            description="Refresh the monitoring data to try again."
          />
        ) : traces.length === 0 ? (
          <EmptyState
            title="No recent traces"
            description="No traces were returned by the recent trace endpoint."
          />
        ) : (
          traces.map((trace, index) => (
            <article
              key={`${trace.trace_id}-${index}`}
              className="flex items-start gap-2 rounded-xl border border-slate-200 p-3 transition-colors hover:border-orange-200 hover:bg-orange-50/40"
            >
              <button
                type="button"
                onClick={() =>
                  onSelect(trace.trace_id)
                }
                className="min-w-0 flex-1 text-left"
              >
                <p className="break-all text-xs font-bold">
                  {trace.root_name ||
                    "Request trace"}
                </p>

                <p className="mt-2 text-[11px] text-slate-500">
                  {formatNumber(trace.span_count)}
                  {" spans · "}
                  {formatDuration(trace.duration_ms)}
                </p>

                <p className="mt-2 break-all font-mono text-[10px] text-slate-500">
                  {trace.trace_id}
                </p>
              </button>

              <CopyButton
                value={trace.trace_id}
              />
            </article>
          ))
        )}
      </div>
    </section>
  );
}

function BrowserRequests({
  logs,
  onSelect,
}) {
  return (
    <section className="lm-card min-w-0 overflow-hidden">
      <header className="border-b border-slate-100 p-5">
        <h2 className="flex items-center gap-2 text-lg font-extrabold">
          <Activity className="h-5 w-5 text-sky-500" />
          Browser request history
        </h2>

        <p className="mt-2 text-xs text-slate-500">
          Trace IDs captured from this browser session.
        </p>
      </header>

      <div className="max-h-[500px] space-y-2 overflow-auto p-3">
        {logs.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No browser traces"
            description="Requests containing an X-Trace-Id response header will appear here."
          />
        ) : (
          logs.map((log, index) => (
            <article
              key={`${log.trace_id}-${index}`}
              className="flex items-start gap-2 rounded-xl border border-slate-200 p-3 transition-colors hover:border-orange-200"
            >
              <button
                type="button"
                onClick={() =>
                  onSelect(log.trace_id)
                }
                className="min-w-0 flex-1 text-left"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md bg-slate-100 px-2 py-1 font-mono text-[10px] font-bold">
                    {log.method || "GET"}
                  </span>

                  <span
                    className={`text-[10px] font-bold ${
                      Number(log.status) >= 400
                        ? "text-red-600"
                        : "text-slate-500"
                    }`}
                  >
                    HTTP {log.status ?? "—"}
                  </span>
                </div>

                <p className="mt-2 break-all text-xs font-semibold">
                  {log.path}
                </p>

                <p className="mt-2 break-all font-mono text-[10px] text-slate-500">
                  {log.trace_id}
                </p>

                <p className="mt-2 text-[10px] text-slate-400">
                  {formatDate(log.at)}
                </p>
              </button>

              <CopyButton
                value={log.trace_id}
              />
            </article>
          ))
        )}
      </div>
    </section>
  );
}

function ObservabilityWorkspace() {
  const [range, setRange] = useState(DEFAULT_TIME_RANGE);
  const [health, setHealth] =
    useState(null);

  const [metrics, setMetrics] =
    useState(null);

  const [alerts, setAlerts] =
    useState(null);

  const [history, setHistory] = useState(null);
  const [traceHistory, setTraceHistory] = useState(null);
  const [selectedWindow, setSelectedWindow] = useState(null);
  const windowData = selectedWindow?.range === range ? selectedWindow.bounds : null;
  const traces = traceHistory?.range === range ? traceHistory.data.traces : null;
  const historicalMetrics = history?.range === range ? history.data : null;

  const [clientLogs, setClientLogs] =
    useState([]);

  const [traceInput, setTraceInput] =
    useState("");

  const [trace, setTrace] =
    useState(null);

  const [loading, setLoading] =
    useState(true);

  const [searching, setSearching] =
    useState(false);

  const [error, setError] =
    useState("");

  const [traceError, setTraceError] =
    useState("");

  const [lastRefresh, setLastRefresh] =
    useState(null);

  const [autoRefresh, setAutoRefresh] =
    useState(false);

  const mounted = useRef(false);
  const refreshRequest = useRef(null);
  const refreshGeneration = useRef(0);
  const traceGeneration = useRef(0);

  const refreshBrowserLogs =
    useCallback(() => {
      if (!mounted.current) return;

      try {
        setClientLogs(
          asArray(getClientTraceLog())
        );
      } catch {
        setClientLogs([]);
      }
    }, []);

  const refresh = useCallback(async () => {
    refreshRequest.current?.abort();
    const controller = new AbortController();
    refreshRequest.current = controller;
    const generation = ++refreshGeneration.current;
    const now = new Date();
    const bounds = timeRangeBounds(range, now);
    setSelectedWindow({ range, bounds });

    setLoading(true);
    setError("");
    setTraceHistory(null);
    setHistory(null);

    try {
      const results =
        await Promise.allSettled([
          getObsHealth(controller.signal),
          getObsMetrics(controller.signal),
          getObsAlerts(controller.signal),
          getObsTraceHistory(30, range, now, controller.signal),
          getObsHistoryMetrics(range, now, controller.signal),
        ]);

      if (
        !mounted.current ||
        generation !== refreshGeneration.current
      ) {
        return;
      }

      const [
        healthResult,
        metricsResult,
        alertsResult,
        tracesResult,
        historyResult,
      ] = results;

      const objectResult = (result) =>
        result.status === "fulfilled" &&
        result.value &&
        typeof result.value === "object" &&
        !Array.isArray(result.value)
          ? result.value
          : null;

      const arrayResult = (result) =>
        result.status === "fulfilled" &&
        Array.isArray(result.value)
          ? result.value
          : null;

      const nextHealth =
        objectResult(healthResult);

      const nextMetrics =
        objectResult(metricsResult);

      const nextAlerts =
        arrayResult(alertsResult);

      const traceData = objectResult(tracesResult);
      const nextTraces = sameTimeWindow(traceData, bounds) && Array.isArray(traceData?.traces)
        ? traceData : null;
      const historyData = objectResult(historyResult);
      const nextHistory = sameTimeWindow(historyData, bounds) && historyData?.coverage === "terminal_jobs_finished_in_window"
        ? historyData : null;

      setHealth(nextHealth);
      setMetrics(nextMetrics);
      setAlerts(nextAlerts);
      setTraceHistory(nextTraces ? { range, data: nextTraces } : null);
      setHistory(nextHistory ? { range, data: nextHistory } : null);

      const unavailable = [
        ["Service health", nextHealth],
        ["Runtime metrics", nextMetrics],
        ["Active alerts", nextAlerts],
        ["Recent traces", nextTraces],
        ["Historical job metrics", nextHistory],
      ]
        .filter(([, value]) => value === null)
        .map(([label]) => label);

      if (unavailable.length) {
        setError(
          `Unavailable monitoring sections: ${unavailable.join(", ")}.`
        );
      }

      if (unavailable.length < 5) {
        setLastRefresh(new Date());
      }

      refreshBrowserLogs();
    } catch (err) {
      if (
        mounted.current &&
        generation === refreshGeneration.current
      ) {
        setError(
          errorMessage(
            err,
            "Unable to refresh monitoring data."
          )
        );
      }
    } finally {
      if (
        generation === refreshGeneration.current
      ) {
        refreshRequest.current = null;

        if (mounted.current) {
          setLoading(false);
        }
      }
    }
  }, [refreshBrowserLogs, range]);

  useEffect(() => {
    mounted.current = true;
    setSearching(false);
    refreshBrowserLogs();
    refresh();

    window.addEventListener(
      "legalmind:trace",
      refreshBrowserLogs
    );

    return () => {
      mounted.current = false;
      refreshGeneration.current += 1;
      traceGeneration.current += 1;
      refreshRequest.current?.abort();
      refreshRequest.current = null;

      window.removeEventListener(
        "legalmind:trace",
        refreshBrowserLogs
      );
    };
  }, [refresh, refreshBrowserLogs]);

  useEffect(() => {
    if (!autoRefresh) return undefined;

    const timer = window.setInterval(
      () => {
        if (
          document.visibilityState === "visible"
        ) {
          refresh();
        }
      },
      30000
    );

    return () =>
      window.clearInterval(timer);
  }, [autoRefresh, refresh]);

  async function inspect(value) {
    const id = normalizeTraceId(value);

    const generation =
      ++traceGeneration.current;

    setTraceInput(id);
    setTraceError("");
    setTrace(null);

    if (!validTraceId(id)) {
      setSearching(false);

      setTraceError(
        "Enter a valid non-zero, 32-character hexadecimal trace ID."
      );

      return;
    }

    setSearching(true);

    document
      .getElementById("trace-explorer")
      ?.scrollIntoView({
        behavior: "auto",
        block: "start",
      });

    try {
      const result =
        await getObsTraceDetail(id);

      if (
        !mounted.current ||
        generation !== traceGeneration.current
      ) {
        return;
      }

      if (
        normalizeTraceId(result?.trace_id) !== id ||
        !Array.isArray(result?.spans)
      ) {
        throw new Error(
          "Unexpected trace response from the backend."
        );
      }

      if (result.spans.length === 0) {
        throw new Error(
          "The trace contains no returned spans."
        );
      }

      setTrace(result);
    } catch (err) {
      if (
        !mounted.current ||
        generation !== traceGeneration.current
      ) {
        return;
      }

      if (err?.status === 404) {
        setTraceError(
          "Trace not found in the available backend trace sources. It may have expired or may not have been exported yet."
        );
      } else if (err?.status === 503) {
        setTraceError(
          "The trace storage service is currently unavailable. Retry when Jaeger is reachable."
        );
      } else {
        setTraceError(
          errorMessage(
            err,
            "Unable to retrieve the trace."
          )
        );
      }
    } finally {
      if (
        mounted.current &&
        generation === traceGeneration.current
      ) {
        setSearching(false);
      }
    }
  }

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            System operations
          </p>

          <h1 className="lm-page-title mt-2">
            Observability center
          </h1>

          <p className="lm-page-description">
            Monitor service health, agent
            performance and distributed
            execution traces.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <TimeRangeFilter value={range} onChange={setRange} />
          <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-3 text-xs font-semibold text-slate-600">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(event) =>
                setAutoRefresh(
                  event.target.checked
                )
              }
              className="h-4 w-4 accent-orange-500"
            />

            Auto-refresh (30s)
          </label>

          <button
            type="button"
            disabled={loading}
            onClick={refresh}
            className="lm-btn-secondary"
          >
            <RefreshCw
              className={`h-4 w-4 ${
                loading
                  ? "animate-spin"
                  : ""
              }`}
            />

            Refresh data
          </button>
        </div>
      </header>
      <p className="rounded-xl border border-slate-200 bg-white p-3 text-xs leading-6 text-slate-600">The selected range filters persisted terminal-job metrics, retained server traces and browser activity. Health, active alerts and process counters are live diagnostics, independent of the range. Trace retention and recorded job usage may be incomplete.</p>

      <div className="flex items-center gap-2 text-xs text-slate-500">
        <Clock3 className="h-4 w-4" />

        Last refresh:{" "}
        {lastRefresh
          ? formatDate(lastRefresh)
          : "Not yet available"}
        {windowData && <span className="ml-2">{windowLabel(windowData)}</span>}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"
        >
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />

          <p className="flex-1">
            {error}
          </p>

          <button
            type="button"
            aria-label="Dismiss notification"
            onClick={() => setError("")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      <ServiceHealth
        health={health}
        loading={loading && !health}
      />

      <section>
        <p className="lm-eyebrow">Historical intelligence</p>
        <h2 className="mt-2 text-xl font-black">Performance in selected time range</h2>
        <p className="mt-2 text-xs text-slate-500">Jobs are attributed by finish time; calls and tokens reflect persisted workflow steps, not all API traffic.</p>
        {historicalMetrics?.job_runs === 0 && <p role="status" className="mt-3 text-sm">No terminal jobs in this time range.</p>}
        {historicalMetrics?.jobs_without_recorded_steps > 0 && <p className="mt-3 text-xs text-slate-600">{historicalMetrics.jobs_without_recorded_steps} job(s) have no recorded steps.</p>}
        <div className="lm-stagger mt-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
          {HISTORY_METRICS.map(([key, label, Icon, color, type]) => (
            <MetricCard key={key} label={label} icon={Icon} color={color}
              value={formatMetric(historicalMetrics?.[key], type)} loading={loading && !historicalMetrics} />
          ))}
        </div>
      </section>

      <details>
        <summary className="cursor-pointer font-semibold">Live runtime counters (not filtered)</summary>
      <section>
        <p className="lm-eyebrow">
          Runtime intelligence
        </p>

        <h2 className="mt-2 text-xl font-black">
          System performance
        </h2>

        <p className="mt-2 text-xs leading-6 text-slate-500">
          Process-level metrics reported by
          the backend. Counters may reset
          when the service restarts.
        </p>

        <div className="lm-stagger mt-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
          {METRICS.map(
            ([
              key,
              label,
              Icon,
              color,
              type,
            ]) => (
              <MetricCard
                key={key}
                label={label}
                icon={Icon}
                color={color}
                value={formatMetric(
                  metrics?.[key],
                  type
                )}
                loading={loading && !metrics}
              />
            )
          )}
        </div>
      </section>
      </details>

      <TraceExplorer
        trace={trace}
        traceInput={traceInput}
        onInputChange={setTraceInput}
        onSearch={inspect}
        searching={searching}
        error={traceError}
      />

      {traceHistory?.range === range && <p className="text-xs text-slate-500">
        {traceHistory.data.jaeger_available ? "Showing up to 30 retained traces from Jaeger and local memory." : "Jaeger history unavailable; showing only retained local-memory traces."}
      </p>}
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <RecentTraces
          traces={traces}
          loading={loading && traces === null}
          onSelect={inspect}
        />

        <BrowserRequests
          logs={clientLogs.filter(log => inTimeWindow(log.at, windowData))}
          onSelect={inspect}
        />
      </div>

      <ActiveAlerts
        alerts={alerts}
        loading={loading && alerts === null}
      />

      <footer className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-5">
        <LockKeyhole className="mt-0.5 h-4 w-4 shrink-0 text-orange-500" />

        <p className="text-[11px] leading-6 text-slate-500">
          Restricted administrator monitoring
          workspace. Trace data represents
          recorded telemetry and may be incomplete
          because of sampling, export delays,
          retention limits or service failures.
        </p>
      </footer>
    </div>
  );
}

export default function ObservabilityPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div
        role="status"
        className="lm-card flex min-h-[300px] items-center justify-center"
      >
        <Loader2 className="h-7 w-7 animate-spin text-orange-500" />
      </div>
    );
  }

  if (user?.role !== "admin") {
    return (
      <section className="lm-card">
        <EmptyState
          icon={LockKeyhole}
          title="Administrator access required"
          description="System observability is restricted to authorized administrators."
        />
      </section>
    );
  }

  return (
    <ObservabilityWorkspace
      key={
        user.user_id ||
        user.id ||
        user.email ||
        "admin"
      }
    />
  );
}
