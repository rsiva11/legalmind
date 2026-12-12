import TimeRangeFilter from "../components/TimeRangeFilter";
import { DEFAULT_TIME_RANGE, timeRangeParams, timeRangeBounds } from "../utils/timeRange";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { Link } from "react-router-dom";

import {
  Activity,
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock3,
  Copy,
  FileSearch,
  Fingerprint,
  History,
  ListFilter,
  LockKeyhole,
  RefreshCw,
  Search,
  Users,
  X,
} from "lucide-react";

import { apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";

const PAGE_SIZE = 15;

const DEFAULT_FILTERS = {
  range: DEFAULT_TIME_RANGE,
  action: "",
  resourceId: "",
  limit: "50",
};

const TRACE_PATTERN = /^[a-f0-9]{32}$/i;

function pretty(value) {
  return String(value ?? "Unknown")
    .replaceAll("_", " ");
}

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString("en-IN");
}

function timestamp(value) {
  const time = new Date(value || "").getTime();

  return Number.isFinite(time)
    ? time
    : 0;
}

function validTraceId(value) {
  return (
    typeof value === "string" &&
    TRACE_PATTERN.test(value) &&
    value !== "0".repeat(32)
  );
}

async function fetchAuditEvents(filters) {
  const params = timeRangeParams(filters.range);

  const action = filters.action.trim();
  const resourceId = filters.resourceId.trim();

  const limit = Number(filters.limit);

  if (action.length > 80) {
    throw new Error(
      "Action filters must not exceed 80 characters."
    );
  }

  if (resourceId.length > 100) {
    throw new Error(
      "Resource IDs must not exceed 100 characters."
    );
  }

  if (
    !Number.isInteger(limit) ||
    limit < 1 ||
    limit > 200
  ) {
    throw new Error("Invalid audit record limit.");
  }

  if (action) params.set("action", action);

  if (resourceId) {
    params.set("resource_id", resourceId);
  }

  params.set("limit", String(limit));

  const response = await apiRequest(
    `/api/v1/audit?${params.toString()}`
  );

  if (!Array.isArray(response)) {
    throw new Error(
      "Unexpected audit response from the backend."
    );
  }

  if (
    response.some(
      (event) =>
        !event ||
        typeof event !== "object" ||
        Array.isArray(event)
    )
  ) {
    throw new Error("Invalid audit event records.");
  }

  return response;
}

function EmptyState({ title, description }) {
  return (
    <div className="flex min-h-[220px] flex-col items-center justify-center p-8 text-center">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-orange-50 text-orange-500">
        <FileSearch className="h-7 w-7" />
      </div>

      <h3 className="mt-4 text-sm font-extrabold">
        {title}
      </h3>

      <p className="mt-2 max-w-sm text-xs leading-6 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function CopyButton({ value }) {
  const [status, setStatus] = useState("idle");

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

      setStatus("copied");
    } catch {
      if (!mounted.current) return;

      setStatus("failed");
    }

    timer.current = window.setTimeout(
      () => setStatus("idle"),
      1800
    );
  }

  return (
    <button
      type="button"
      disabled={!value}
      onClick={copy}
      title={
        status === "copied"
          ? "Copied"
          : status === "failed"
            ? "Copy unavailable. Select text manually."
            : "Copy identifier"
      }
      aria-label={
        status === "copied"
          ? "Identifier copied"
          : status === "failed"
            ? "Copy failed"
            : "Copy identifier"
      }
      className="shrink-0 rounded-lg border border-slate-200 p-2 text-slate-500 transition-colors hover:border-orange-200 hover:bg-orange-50 hover:text-orange-600 disabled:opacity-40"
    >
      {status === "copied" ? (
        <CheckCircle2 className="h-4 w-4 text-emerald-500" />
      ) : status === "failed" ? (
        <AlertCircle className="h-4 w-4 text-red-500" />
      ) : (
        <Copy className="h-4 w-4" />
      )}
    </button>
  );
}

function AuditMetric({
  title,
  value,
  description,
  icon: Icon,
  color,
}) {
  return (
    <article className="lm-card-hover p-5">
      <div
        className="grid h-10 w-10 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}15`,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      <p className="mt-4 text-2xl font-black tabular-nums">
        {value ?? "—"}
      </p>

      <p className="mt-2 text-xs font-bold">
        {title}
      </p>

      <p className="mt-1 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </article>
  );
}

function RoleLabel({ role }) {
  const normalized = String(
    role || "unknown"
  ).toLowerCase();

  const admin = normalized === "admin";

  return (
    <span
      className={`inline-flex rounded-md px-2 py-1 text-[10px] font-bold ${
        admin
          ? "bg-zinc-900 text-orange-300"
          : "bg-slate-100 text-slate-600"
      }`}
    >
      {normalized}
    </span>
  );
}

function EventDetails({ event }) {
  const fields = [
    ["Audit ID", event.audit_id, true],
    ["Action", event.action, false],
    ["Actor ID", event.actor_id, true],
    ["Actor role", event.actor_role, false],
    ["Resource type", event.resource_type, false],
    ["Resource ID", event.resource_id, true],
    ["Recorded time", formatDate(event.created_at), false],
    ["Trace ID", event.trace_id, true],
  ];

  return (
    <div className="border-y border-orange-100 bg-orange-50/30 p-5">
      <div className="flex items-center gap-2">
        <Fingerprint className="h-5 w-5 text-orange-500" />

        <h3 className="text-sm font-extrabold">
          Audit event inspector
        </h3>
      </div>

      <dl className="mt-4 grid gap-3 md:grid-cols-2">
        {fields.map(([label, value, copyable]) => (
          <div
            key={label}
            className="min-w-0 rounded-xl border border-slate-200 bg-white p-3"
          >
            <dt className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              {label}
            </dt>

            <dd className="mt-2 flex items-center gap-2">
              <span className="min-w-0 flex-1 break-all font-mono text-xs text-slate-700">
                {value ?? "—"}
              </span>

              {copyable && value && (
                <CopyButton value={value} />
              )}
            </dd>
          </div>
        ))}
      </dl>

      {validTraceId(event.trace_id) && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <CopyButton value={event.trace_id} />

          <Link
            to="/observability"
            className="inline-flex items-center gap-2 text-xs font-bold text-orange-600"
          >
            Open trace explorer
            <ArrowRight className="h-4 w-4" />
          </Link>

          <p className="text-[11px] text-slate-500">
            Copy the trace ID and paste it into
            the Jaeger trace search.
          </p>
        </div>
      )}
    </div>
  );
}

function AuditFilters({
  draft,
  setDraft,
  onApply,
  onReset,
  loading,
}) {
  function update(field, value) {
    setDraft((previous) => ({
      ...previous,
      [field]: value,
    }));
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onApply();
      }}
      className="lm-card p-5"
    >
      <h2 className="flex items-center gap-2 text-sm font-extrabold">
        <ListFilter className="h-5 w-5 text-orange-500" />
        Server-side filters
      </h2>

      <p className="mt-2 text-xs leading-6 text-slate-500">
        Action and resource filters use exact
        values supported by the audit endpoint.
      </p>

      <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-[1fr_1fr_150px]">
        <label className="block">
          <span className="lm-label">
            Exact action
          </span>

          <input
            type="text"
            value={draft.action}
            maxLength={80}
            onChange={(event) =>
              update("action", event.target.value)
            }
            placeholder="review_decided"
            className="lm-input mt-2"
          />
        </label>

        <label className="block">
          <span className="lm-label">
            Exact resource ID
          </span>

          <input
            type="text"
            value={draft.resourceId}
            maxLength={100}
            onChange={(event) =>
              update("resourceId", event.target.value)
            }
            placeholder="Resource identifier"
            className="lm-input mt-2"
          />
        </label>

        <label className="block">
          <span className="lm-label">
            Record limit
          </span>

          <select
            value={draft.limit}
            onChange={(event) =>
              update("limit", event.target.value)
            }
            className="lm-input mt-2"
          >
            <option value="25">25 records</option>
            <option value="50">50 records</option>
            <option value="100">100 records</option>
            <option value="200">200 records</option>
          </select>
        </label>
      </div>

      <div className="mt-5 flex flex-wrap gap-3">
        <button
          type="submit"
          disabled={loading}
          className="lm-btn-primary"
        >
          <ListFilter className="h-4 w-4" />
          Apply filters
        </button>

        <button
          type="button"
          disabled={loading}
          onClick={onReset}
          className="lm-btn-secondary"
        >
          Reset filters
        </button>
      </div>
    </form>
  );
}

function AuditWorkspace() {
  const [events, setEvents] = useState(null);

  const [draft, setDraft] = useState({
    ...DEFAULT_FILTERS,
  });

  const [applied, setApplied] = useState({
    ...DEFAULT_FILTERS,
  });

  const [query, setQuery] = useState("");
  const [role, setRole] = useState("all");
  const [descending, setDescending] = useState(true);
  const [page, setPage] = useState(1);
  const [expandedId, setExpandedId] = useState(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(null);

  const mounted = useRef(false);
  const generation = useRef(0);

  const load = useCallback(async (filters) => {
    const current = ++generation.current;

    setLoading(true);
    setError("");
    setEvents(null);
    setExpandedId(null);
    setPage(1);

    try {
      const response = await fetchAuditEvents(filters);

      if (
        !mounted.current ||
        current !== generation.current
      ) {
        return;
      }

      setEvents(response);
      setUpdatedAt(new Date());
    } catch (err) {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setError(
          typeof err?.message === "string"
            ? err.message
            : "Unable to retrieve audit history."
        );
      }
    } finally {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;

    load(DEFAULT_FILTERS);

    return () => {
      mounted.current = false;
      generation.current += 1;
    };
  }, [load]);

  const records = useMemo(
    () => events || [],
    [events]
  );

  const roles = useMemo(
    () =>
      [...new Set(
        records
          .map((event) => event.actor_role)
          .filter(Boolean)
      )].sort(),
    [records]
  );

  const stats = useMemo(() => {
    if (events === null) return null;

    return {
      count: records.length,

      actions: new Set(
        records
          .map((event) => event.action)
          .filter(Boolean)
      ).size,

      actors: new Set(
        records
          .map((event) => event.actor_id)
          .filter(Boolean)
      ).size,

      traced: records.filter(
        (event) => validTraceId(event.trace_id)
      ).length,
    };
  }, [events, records]);

  const filtered = useMemo(() => {
    const search = query.trim().toLowerCase();

    return records
      .filter((event) => {
        const roleMatches =
          role === "all" ||
          event.actor_role === role;

        const searchMatches =
          !search ||
          [
            event.audit_id,
            event.action,
            pretty(event.action),
            event.actor_id,
            event.actor_role,
            event.resource_type,
            event.resource_id,
            event.trace_id,
          ]
            .join(" ")
            .toLowerCase()
            .includes(search);

        return roleMatches && searchMatches;
      })
      .sort((left, right) =>
        descending
          ? timestamp(right.created_at) -
            timestamp(left.created_at)
          : timestamp(left.created_at) -
            timestamp(right.created_at)
      );
  }, [records, query, role, descending]);

  const totalPages = Math.max(
    1,
    Math.ceil(filtered.length / PAGE_SIZE)
  );

  const currentPage = Math.min(
    page,
    totalPages
  );

  const start = (currentPage - 1) * PAGE_SIZE;

  const visible = filtered.slice(
    start,
    start + PAGE_SIZE
  );

  function resetLocalFilters() {
    setQuery("");
    setRole("all");
    setPage(1);
    setExpandedId(null);
  }

  function applyFilters() {
    const next = {
      action: draft.action.trim(),
      resourceId: draft.resourceId.trim(),
      limit: draft.limit,
      range: applied.range,
    };

    setApplied(next);
    resetLocalFilters();
    load(next);
  }

  function resetFilters() {
    const next = { ...DEFAULT_FILTERS, range: applied.range };

    setDraft(next);
    setApplied(next);
    resetLocalFilters();
    load(next);
  }

  function changeRange(range) {
    const next = { ...applied, range };
    setDraft(previous => ({ ...previous, range }));
    setApplied(next);
    resetLocalFilters();
    load(next);
  }

  function changePage(next) {
    setPage(next);
    setExpandedId(null);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Operational accountability
          </p>

          <h1 className="lm-page-title mt-2">
            Audit history
          </h1>

          <p className="lm-page-description">
            Inspect recorded operations,
            actor identities, resource references
            and distributed trace identifiers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
        <TimeRangeFilter value={applied.range} onChange={changeRange} />
        <button
          type="button"
          disabled={loading}
          onClick={() => load(applied)}
          className="lm-btn-secondary"
        >
          <RefreshCw
            className={`h-4 w-4 ${
              loading ? "animate-spin" : ""
            }`}
          />

          Refresh records
        </button>
        </div>
      </header>
      <p className="text-xs text-slate-600">The server applies the selected UTC window before the record limit. Summary counts, search and local pagination describe only the loaded records, not the complete period.</p>

      <section className="relative isolate overflow-hidden rounded-[28px] border border-zinc-800 bg-[#142019] p-6 text-white sm:p-8">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-20 -top-20 -z-10 h-80 w-80 rounded-full bg-orange-500/15 blur-[100px]"
        />

        <div className="flex flex-wrap items-center justify-between gap-5">
          <div>
            <p className="text-[10px] font-black uppercase tracking-widest text-orange-400">
              Governance intelligence
            </p>

            <h2 className="mt-3 text-2xl font-black">
              Every recorded operation matters.
            </h2>

            <p className="mt-3 max-w-xl text-xs leading-6 text-zinc-400">
              Traceable operational history
              for authorized administrative
              investigation and oversight.
            </p>

            <p className="mt-5 flex items-center gap-2 text-[11px] text-zinc-400">
              <Clock3 className="h-4 w-4" />

              Last successful retrieval:{" "}
              {formatDate(updatedAt)}
            </p>
          </div>

          <div className="motion-safe:animate-float-slow grid h-20 w-20 place-items-center rounded-[24px] border border-orange-500/30 bg-orange-500/10 text-orange-400">
            <History className="h-10 w-10" />
          </div>
        </div>
      </section>

      <div className="lm-stagger grid grid-cols-2 gap-4 xl:grid-cols-4">
        <AuditMetric
          title="Loaded events"
          value={stats?.count}
          description="Current backend sample"
          icon={History}
          color="#b8ff5d"
        />

        <AuditMetric
          title="Action types"
          value={stats?.actions}
          description="Distinct recorded actions"
          icon={Activity}
          color="#8b5cf6"
        />

        <AuditMetric
          title="Unique actors"
          value={stats?.actors}
          description="Distinct actor identifiers"
          icon={Users}
          color="#0ea5e9"
        />

        <AuditMetric
          title="Trace-linked events"
          value={stats?.traced}
          description="Valid trace identifiers"
          icon={Fingerprint}
          color="#059669"
        />
      </div>

      <AuditFilters
        draft={draft}
        setDraft={setDraft}
        onApply={applyFilters}
        onReset={resetFilters}
        loading={loading}
      />

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />

          <p className="min-w-0 flex-1 break-words">
            {error}
          </p>
        </div>
      )}

      <section className="lm-card min-w-0 overflow-hidden">
        <header className="p-5">
          <h2 className="text-lg font-extrabold">
            Recorded activity
          </h2>

          <p className="mt-2 text-xs leading-6 text-slate-500">
            Search and filter the loaded audit
            sample without additional API requests.
          </p>

          <div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_180px]">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />

              <input
                type="search"
                aria-label="Search loaded audit events"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  setPage(1);
                  setExpandedId(null);
                }}
                placeholder="Search action, actor, resource or trace..."
                className="lm-input"
                style={{ paddingLeft: "2.5rem" }}
              />
            </div>

            <select
              aria-label="Filter actor role"
              value={role}
              onChange={(event) => {
                setRole(event.target.value);
                setPage(1);
                setExpandedId(null);
              }}
              className="lm-input"
            >
              <option value="all">
                All actor roles
              </option>

              {roles.map((name) => (
                <option
                  key={name}
                  value={name}
                >
                  {name}
                </option>
              ))}
            </select>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-slate-500">
              {events === null
                ? "Records unavailable"
                : `${filtered.length} matching of ${records.length} loaded events`}
            </p>

            <button
              type="button"
              onClick={() => {
                setDescending((value) => !value);
                setPage(1);
                setExpandedId(null);
              }}
              className="inline-flex items-center gap-2 text-xs font-bold text-slate-600 hover:text-orange-600"
            >
              <Clock3 className="h-4 w-4" />

              {descending
                ? "Newest first"
                : "Oldest first"}
            </button>
          </div>
        </header>

        {loading ? (
          <div
            role="status"
            aria-label="Loading audit records"
            className="space-y-3 border-t border-slate-100 p-5"
          >
            {Array.from(
              { length: 5 },
              (_, index) => (
                <div
                  key={index}
                  className="lm-skeleton h-16"
                />
              )
            )}
          </div>
        ) : events === null ? (
          <EmptyState
            title="Audit records unavailable"
            description="Refresh the records to retry the audit request."
          />
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No matching audit events"
            description="No records match the current server and local filters."
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[950px] text-xs">
                <thead className="border-y border-slate-200 bg-slate-50 text-left text-slate-500">
                  <tr>
                    <th scope="col" className="w-12 p-4">
                      <span className="sr-only">
                        Details
                      </span>
                    </th>

                    <th scope="col" className="p-4">
                      Recorded time
                    </th>

                    <th scope="col" className="p-4">
                      Action
                    </th>

                    <th scope="col" className="p-4">
                      Actor
                    </th>

                    <th scope="col" className="p-4">
                      Resource
                    </th>

                    <th scope="col" className="p-4">
                      Trace ID
                    </th>
                  </tr>
                </thead>

                {visible.map((event, index) => {
                  const id =
                    `${event.audit_id || "event"}-${start + index}`;

                  const expanded =
                    expandedId === id;

                  return (
                    <tbody
                      key={id}
                      className="border-b border-slate-100"
                    >
                      <tr className="transition-colors hover:bg-orange-50/30">
                        <td className="p-3">
                          <button
                            type="button"
                            aria-expanded={expanded}
                            aria-label={
                              expanded
                                ? "Collapse event details"
                                : "Expand event details"
                            }
                            onClick={() =>
                              setExpandedId(
                                expanded ? null : id
                              )
                            }
                            className="rounded-lg p-2 text-slate-500 hover:bg-orange-50 hover:text-orange-600"
                          >
                            {expanded ? (
                              <ChevronDown className="h-4 w-4" />
                            ) : (
                              <ChevronRight className="h-4 w-4" />
                            )}
                          </button>
                        </td>

                        <td className="whitespace-nowrap p-4 text-slate-500">
                          {formatDate(event.created_at)}
                        </td>

                        <td className="p-4">
                          <span className="break-words font-extrabold capitalize">
                            {pretty(event.action)}
                          </span>
                        </td>

                        <td className="p-4">
                          <p className="max-w-[180px] break-all font-mono text-[11px] text-slate-600">
                            {event.actor_id || "—"}
                          </p>

                          <div className="mt-2">
                            <RoleLabel
                              role={event.actor_role}
                            />
                          </div>
                        </td>

                        <td className="p-4">
                          <p className="font-semibold capitalize">
                            {pretty(event.resource_type)}
                          </p>

                          <p className="mt-2 max-w-[180px] break-all font-mono text-[10px] text-slate-500">
                            {event.resource_id || "—"}
                          </p>
                        </td>

                        <td className="p-4">
                          <div className="flex items-center gap-2">
                            <span className="max-w-[150px] break-all font-mono text-[10px] text-slate-500">
                              {event.trace_id || "—"}
                            </span>

                            {event.trace_id && (
                              <CopyButton
                                value={event.trace_id}
                              />
                            )}
                          </div>
                        </td>
                      </tr>

                      {expanded && (
                        <tr>
                          <td colSpan={6}>
                            <EventDetails event={event} />
                          </td>
                        </tr>
                      )}
                    </tbody>
                  );
                })}
              </table>
            </div>

            <footer className="flex flex-wrap items-center justify-between gap-4 p-5">
              <p className="text-xs text-slate-500">
                Showing {start + 1}–
                {Math.min(
                  start + PAGE_SIZE,
                  filtered.length
                )}{" "}
                of {filtered.length} records
              </p>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() =>
                    changePage(currentPage - 1)
                  }
                  className="lm-btn-secondary"
                >
                  Previous
                </button>

                <span className="text-xs font-bold tabular-nums">
                  {currentPage} / {totalPages}
                </span>

                <button
                  type="button"
                  disabled={currentPage >= totalPages}
                  onClick={() =>
                    changePage(currentPage + 1)
                  }
                  className="lm-btn-secondary"
                >
                  Next
                </button>
              </div>
            </footer>
          </>
        )}
      </section>

      <footer className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-5">
        <LockKeyhole className="mt-0.5 h-5 w-5 shrink-0 text-orange-500" />

        <p className="text-[11px] leading-6 text-slate-500">
          This read-only workspace displays
          records returned by the administrator
          audit endpoint. Results are limited
          to the requested recent sample.
          Record visibility does not establish
          cryptographic immutability or complete
          coverage of all application operations.
        </p>
      </footer>
    </div>
  );
}

export default function AuditPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div
        role="status"
        className="lm-card flex min-h-[300px] items-center justify-center"
      >
        <RefreshCw className="h-7 w-7 animate-spin text-orange-500" />
      </div>
    );
  }

  if (user?.role !== "admin") {
    return (
      <section className="lm-card">
        <EmptyState
          title="Administrator access required"
          description="Audit history is restricted to authorized administrators."
        />
      </section>
    );
  }

  return (
    <AuditWorkspace
      key={user.user_id || user.id || user.email || "admin"}
    />
  );
}
