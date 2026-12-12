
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
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  EyeOff,
  FileCheck2,
  Fingerprint,
  History,
  KeyRound,
  LockKeyhole,
  RefreshCw,
  Shield,
  ShieldCheck,
  Users,
  Workflow,
} from "lucide-react";

import {
  getObsAlerts,
  getObsMetrics,
  getReviewQueue,
  listAuditEvents,
} from "../api/governance";

import { useAuth } from "../context/AuthContext";

const CONTROLS = [
  {
    title: "Identity and authorization",
    category: "Access control",
    icon: KeyRound,
    color: "#b8ff5d",
    description:
      "JWT authentication with user and administrator roles. Administrative operations require backend authorization.",
  },
  {
    title: "Resource ownership",
    category: "Data isolation",
    icon: LockKeyhole,
    color: "#0ea5e9",
    description:
      "Document, job and conversation access is governed by backend ownership and privileged-access policies.",
  },
  {
    title: "HTTP security",
    category: "Application security",
    icon: Shield,
    color: "#6366f1",
    description:
      "Application security headers and cache-control policies protect supported HTTP responses.",
  },
  {
    title: "Input and prompt guardrails",
    category: "AI security",
    icon: AlertTriangle,
    color: "#d97706",
    description:
      "Input screening and prompt guardrails reduce exposure to malicious instructions and unsafe content.",
  },
  {
    title: "Retrieval and tool controls",
    category: "Agent security",
    icon: Workflow,
    color: "#8b5cf6",
    description:
      "Retrieval screening, tool permissions and execution limits constrain agent operations.",
  },
  {
    title: "Evidence verification",
    category: "Output integrity",
    icon: Fingerprint,
    color: "#059669",
    description:
      "Evidence references, quotations and numerical claims are checked before supported findings are released.",
  },
  {
    title: "Mandatory human oversight",
    category: "Release governance",
    icon: Users,
    color: "#ec4899",
    description:
      "Flagged results require human review before release. Administrators cannot approve their own submitted analysis.",
  },
  {
    title: "Observability privacy",
    category: "Telemetry governance",
    icon: EyeOff,
    color: "#0891b2",
    description:
      "Trace attribute allowlists restrict exported application telemetry to permitted operational metadata.",
  },
  {
    title: "Audit accountability",
    category: "Operational governance",
    icon: History,
    color: "#64748b",
    description:
      "Recorded audit events associate supported operations with actors, resources and trace identifiers.",
  },
];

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

function count(value) {
  return typeof value === "number" &&
    Number.isFinite(value) &&
    value >= 0
    ? value.toLocaleString("en-IN")
    : "—";
}

function EmptyState({ title, description }) {
  return (
    <div className="flex min-h-[160px] flex-col items-center justify-center p-6 text-center">
      <Shield className="h-8 w-8 text-orange-400" />

      <h3 className="mt-4 text-sm font-extrabold">
        {title}
      </h3>

      <p className="mt-2 max-w-sm text-xs leading-6 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function GovernanceMetric({
  title,
  value,
  description,
  icon: Icon,
  color,
  destination,
  loading,
}) {
  return (
    <article className="lm-card-hover relative overflow-hidden p-5">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-8 -top-8 h-24 w-24 rounded-full opacity-10 blur-2xl"
        style={{ backgroundColor: color }}
      />

      <div
        className="grid h-11 w-11 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}15`,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      {loading ? (
        <div className="lm-skeleton mt-4 h-9 w-20" />
      ) : (
        <p className="mt-4 text-3xl font-black tabular-nums">
          {count(value)}
        </p>
      )}

      <h3 className="mt-2 text-sm font-extrabold">
        {title}
      </h3>

      <p className="mt-2 text-xs leading-5 text-slate-500">
        {description}
      </p>

      {destination && (
        <Link
          to={destination}
          className="mt-4 inline-flex items-center gap-2 text-xs font-bold text-orange-600 hover:text-orange-700"
        >
          Open workspace
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      )}
    </article>
  );
}

function SecurityHero() {
  return (
    <section className="relative isolate overflow-hidden rounded-[28px] border border-zinc-800 bg-[#142019] p-6 text-white shadow-xl sm:p-8">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-20 -top-20 -z-10 h-80 w-80 rounded-full bg-orange-500/15 blur-[100px]"
      />

      <div className="flex flex-wrap items-center justify-between gap-6">
        <div className="max-w-2xl">
          <p className="text-[10px] font-black uppercase tracking-[0.2em] text-orange-400">
            LegalMind trust center
          </p>

          <h2 className="mt-4 text-3xl font-black tracking-tight">
            Responsible legal intelligence.
          </h2>

          <p className="mt-4 text-sm leading-7 text-zinc-400">
            Centralized oversight of authorization,
            evidence integrity, human review and
            operational accountability.
          </p>

          <div className="mt-6 inline-flex items-center gap-2 rounded-xl border border-orange-500/20 bg-orange-500/10 px-4 py-3 text-xs font-bold text-orange-300">
            <LockKeyhole className="h-4 w-4" />
            Administrator workspace
          </div>
        </div>

        <div className="motion-safe:animate-float-slow grid h-28 w-28 place-items-center rounded-[32px] border border-orange-500/30 bg-orange-500/10 text-orange-400">
          <ShieldCheck className="h-14 w-14" />
        </div>
      </div>
    </section>
  );
}

function SecurityControls() {
  return (
    <section>
      <p className="lm-eyebrow">
        Defense architecture
      </p>

      <h2 className="mt-2 text-xl font-black">
        Security control catalog
      </h2>

      <p className="mt-2 text-xs leading-6 text-slate-500">
        Documented application safeguards.
        This catalog is not a live security
        attestation or compliance certification.
      </p>

      <div className="lm-stagger mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {CONTROLS.map((control) => {
          const Icon = control.icon;

          return (
            <article
              key={control.title}
              className="lm-card-hover p-5"
            >
              <div className="flex items-start justify-between gap-3">
                <div
                  className="grid h-12 w-12 place-items-center rounded-2xl"
                  style={{
                    color: control.color,
                    backgroundColor:
                      `${control.color}15`,
                  }}
                >
                  <Icon className="h-6 w-6" />
                </div>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                  Documented
                </span>
              </div>

              <p
                className="mt-4 text-[10px] font-bold uppercase tracking-wider"
                style={{ color: control.color }}
              >
                {control.category}
              </p>

              <h3 className="mt-2 text-sm font-extrabold">
                {control.title}
              </h3>

              <p className="mt-3 text-xs leading-6 text-slate-500">
                {control.description}
              </p>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function AccessMatrix() {
  const permissions = [
    ["Upload and manage permitted documents", true, true],
    ["Contract analysis and report access", true, true],
    ["Legal assistant and private chat", true, true],
    ["Human review decisions", false, true],
    ["Security governance", false, true],
    ["Audit history", false, true],
    ["Observability and cost analytics", false, true],
    ["User administration", false, true],
  ];

  return (
    <section className="lm-card overflow-hidden">
      <header className="p-5 sm:p-6">
        <h2 className="flex items-center gap-2 text-lg font-extrabold">
          <KeyRound className="h-5 w-5 text-orange-500" />
          Role authorization matrix
        </h2>

        <p className="mt-2 text-xs leading-6 text-slate-500">
          Application role capabilities.
          Resource ownership, account status
          and release policies still apply.
        </p>
      </header>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[500px] text-xs">
          <thead className="border-y border-slate-200 bg-slate-50">
            <tr>
              <th scope="col" className="p-4 text-left">
                Capability
              </th>

              <th scope="col" className="p-4 text-center">
                User
              </th>

              <th scope="col" className="p-4 text-center">
                Administrator
              </th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-100">
            {permissions.map(
              ([name, user, admin]) => (
                <tr key={name}>
                  <td className="p-4 font-semibold text-slate-700">
                    {name}
                  </td>

                  {[user, admin].map(
                    (allowed, index) => (
                      <td
                        key={index}
                        className="p-4 text-center"
                      >
                        {allowed ? (
                          <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-700">
                            <CheckCircle2 className="h-4 w-4" />
                            Permitted
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 text-slate-400">
                            <LockKeyhole className="h-3.5 w-3.5" />
                            Restricted
                          </span>
                        )}
                      </td>
                    )
                  )}
                </tr>
              )
            )}
          </tbody>
        </table>
      </div>

      <p className="border-t border-slate-100 p-4 text-[11px] leading-6 text-slate-500">
        Administrators retain core application
        capabilities but remain subject to
        mandatory review and private-resource
        access restrictions.
      </p>
    </section>
  );
}

function SecurityAlerts({ alerts, loading }) {
  return (
    <section className="lm-card p-5 sm:p-6">
      <h2 className="flex items-center gap-2 text-lg font-extrabold">
        <AlertTriangle className="h-5 w-5 text-amber-500" />
        Active operational alerts
      </h2>

      <p className="mt-2 text-xs text-slate-500">
        Backend-reported reliability and threshold signals.
      </p>

      {loading ? (
        <div className="lm-skeleton mt-5 h-24" />
      ) : alerts === null ? (
        <EmptyState
          title="Alerts unavailable"
          description="The alert endpoint did not return usable information."
        />
      ) : alerts.length === 0 ? (
        <div className="mt-5 flex items-start gap-3 rounded-xl border border-emerald-100 bg-emerald-50 p-4 text-xs leading-6 text-emerald-800">
          <CheckCircle2 className="mt-1 h-4 w-4 shrink-0" />

          <p>
            No active alerts were reported.
            This does not establish that all
            security controls are functioning.
          </p>
        </div>
      ) : (
        <div className="mt-5 max-h-[400px] space-y-3 overflow-auto">
          {alerts.map((alert, index) => (
            <article
              key={`${alert.code}-${index}`}
              className="rounded-xl border border-amber-200 bg-amber-50 p-4"
            >
              <p className="text-xs font-extrabold capitalize text-amber-900">
                {pretty(alert.severity)}
                {" · "}
                {pretty(alert.code)}
              </p>

              <p className="mt-2 break-words text-xs leading-6 text-amber-800">
                {String(
                  alert.message ||
                  "No additional message."
                )}
              </p>
            </article>
          ))}
        </div>
      )}

      <Link
        to="/observability"
        className="mt-5 inline-flex items-center gap-2 text-xs font-bold text-orange-600"
      >
        Open observability
        <ArrowRight className="h-4 w-4" />
      </Link>
    </section>
  );
}

function RecentActivity({ events, loading }) {
  return (
    <section className="lm-card p-5 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="flex items-center gap-2 text-lg font-extrabold">
          <History className="h-5 w-5 text-orange-500" />
          Recent audit activity
        </h2>

        <Link
          to="/audit"
          className="inline-flex items-center gap-2 text-xs font-bold text-orange-600"
        >
          View audit history
          <ArrowRight className="h-4 w-4" />
        </Link>
      </header>

      {loading ? (
        <div className="mt-5 space-y-3">
          <div className="lm-skeleton h-16" />
          <div className="lm-skeleton h-16" />
          <div className="lm-skeleton h-16" />
        </div>
      ) : events === null ? (
        <EmptyState
          title="Audit activity unavailable"
          description="Refresh the dashboard to retrieve audit records."
        />
      ) : events.length === 0 ? (
        <EmptyState
          title="No audit activity returned"
          description="Recorded operations will appear here when available."
        />
      ) : (
        <div className="mt-5 space-y-3">
          {events.slice(0, 8).map(
            (event, index) => (
              <article
                key={`${event.audit_id}-${index}`}
                className="flex items-start gap-3 rounded-xl border border-slate-200 p-3 transition-colors hover:border-orange-200"
              >
                <div className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-500">
                  <Activity className="h-4 w-4" />
                </div>

                <div className="min-w-0 flex-1">
                  <p className="break-words text-xs font-extrabold capitalize">
                    {pretty(event.action)}
                  </p>

                  <p className="mt-2 break-all text-[11px] text-slate-500">
                    {event.actor_id || "Unknown actor"}
                    {" · "}
                    {event.actor_role || "Unknown role"}
                  </p>

                  <p className="mt-2 text-[10px] text-slate-400">
                    {formatDate(event.created_at)}
                  </p>
                </div>
              </article>
            )
          )}
        </div>
      )}
    </section>
  );
}

function GovernanceWorkspace() {
  const [data, setData] = useState({
    queue: null,
    alerts: null,
    metrics: null,
    audits: null,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState(null);

  const mounted = useRef(false);
  const generation = useRef(0);
  const busy = useRef(false);

  const refresh = useCallback(async () => {
    if (busy.current) return;

    busy.current = true;

    const current = ++generation.current;

    setLoading(true);
    setError("");

    try {
      const results = await Promise.allSettled([
        getReviewQueue(),
        getObsAlerts(),
        getObsMetrics(),
        listAuditEvents(),
      ]);

      if (
        !mounted.current ||
        current !== generation.current
      ) {
        return;
      }

      const arrayValue = (result) =>
        result.status === "fulfilled" &&
        Array.isArray(result.value)
          ? result.value
          : null;

      const objectValue = (result) =>
        result.status === "fulfilled" &&
        result.value &&
        typeof result.value === "object" &&
        !Array.isArray(result.value)
          ? result.value
          : null;

      const next = {
        queue: arrayValue(results[0]),
        alerts: arrayValue(results[1]),
        metrics: objectValue(results[2]),
        audits: arrayValue(results[3]),
      };

      setData(next);

      const unavailable = [
        ["Review queue", next.queue],
        ["Operational alerts", next.alerts],
        ["Runtime metrics", next.metrics],
        ["Audit records", next.audits],
      ]
        .filter(([, value]) => value === null)
        .map(([name]) => name);

      if (unavailable.length) {
        setError(
          `Unavailable sections: ${unavailable.join(", ")}.`
        );
      }

      if (unavailable.length < 4) {
        setUpdatedAt(new Date());
      }
    } catch {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setError("Unable to retrieve governance information.");
      }
    } finally {
      if (current === generation.current) {
        busy.current = false;

        if (mounted.current) {
          setLoading(false);
        }
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    busy.current = false;

    refresh();

    return () => {
      mounted.current = false;
      generation.current += 1;
      busy.current = false;
    };
  }, [refresh]);

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Enterprise trust and oversight
          </p>

          <h1 className="lm-page-title mt-2">
            Security & Governance
          </h1>

          <p className="lm-page-description">
            Monitor governance controls,
            authorization and accountable
            AI operations.
          </p>
        </div>

        <button
          type="button"
          disabled={loading}
          onClick={refresh}
          className="lm-btn-secondary"
        >
          <RefreshCw
            className={`h-4 w-4 ${
              loading ? "animate-spin" : ""
            }`}
          />
          Refresh data
        </button>
      </header>

      <p className="flex items-center gap-2 text-xs text-slate-500">
        <Clock3 className="h-4 w-4" />
        Last retrieved: {formatDate(updatedAt)}
      </p>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
          {error}
        </div>
      )}

      <SecurityHero />

      <div className="lm-stagger grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <GovernanceMetric
          title="Pending reviews"
          value={data.queue?.length}
          description="Records returned by the review queue."
          icon={Users}
          color="#d97706"
          destination="/review"
          loading={loading && data.queue === null}
        />

        <GovernanceMetric
          title="Verification failures"
          value={data.metrics?.verification_failures}
          description="Process-level verification failure counter."
          icon={FileCheck2}
          color="#8b5cf6"
          destination="/observability"
          loading={loading && data.metrics === null}
        />

        <GovernanceMetric
          title="Active alerts"
          value={data.alerts?.length}
          description="Reported operational threshold alerts."
          icon={AlertTriangle}
          color="#dc2626"
          destination="/observability"
          loading={loading && data.alerts === null}
        />

        <GovernanceMetric
          title="Recent audit records"
          value={data.audits?.length}
          description="Loaded audit sample, not lifetime event count."
          icon={History}
          color="#0ea5e9"
          destination="/audit"
          loading={loading && data.audits === null}
        />
      </div>

      <SecurityControls />

      <AccessMatrix />

      <div className="grid items-start gap-5 xl:grid-cols-2">
        <SecurityAlerts
          alerts={data.alerts}
          loading={loading && data.alerts === null}
        />

        <RecentActivity
          events={data.audits}
          loading={loading && data.audits === null}
        />
      </div>

      <footer className="flex items-start gap-3 rounded-2xl border border-slate-200 bg-white p-5">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-orange-500" />

        <p className="text-[11px] leading-6 text-slate-500">
          Backend authorization remains the
          security enforcement boundary.
          This dashboard provides operational
          visibility and does not replace
          security testing, legal review or
          independent compliance assessment.
        </p>
      </footer>
    </div>
  );
}

export default function SecurityGovernancePage() {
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
          description="Security governance is restricted to authorized administrators."
        />
      </section>
    );
  }

  return (
    <GovernanceWorkspace
      key={user.user_id || user.id || user.email || "admin"}
    />
  );
}
