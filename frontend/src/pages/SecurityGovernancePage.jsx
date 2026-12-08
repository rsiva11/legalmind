import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Lock, ShieldAlert, ShieldCheck } from "lucide-react";
import { getObsAlerts, getObsMetrics, getReviewQueue, listAuditEvents } from "../api/governance";

const CONTROLS = [
  { name: "JWT & RBAC", detail: "Bearer JWT + user / reviewer / senior role enforcement" },
  { name: "HTTP Security Headers", detail: "nosniff, X-Frame-Options DENY, Referrer-Policy, no-store" },
  { name: "Input & Prompt Guardrails", detail: "Injection screening + PII masking before storage" },
  { name: "Retrieval & Tool Guardrails", detail: "Suspicious chunk withholding + tool permission limits" },
  { name: "Verification Gate", detail: "Verbatim quote & numeric checks before release" },
  { name: "Observability Privacy", detail: "Metadata-only traces and logs (no raw contract text)" },
];

export default function SecurityGovernancePage() {
  const [queueCount, setQueueCount] = useState(0);
  const [alerts, setAlerts] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [audits, setAudits] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([getReviewQueue(), getObsAlerts(), getObsMetrics(), listAuditEvents()])
      .then(([q, a, m, ev]) => {
        setQueueCount(q.length);
        setAlerts(a);
        setMetrics(m);
        setAudits(ev.slice(0, 8));
      })
      .catch((err) => setError(err.message));
  }, []);

  return (
    <div className="max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Security &amp; Governance</h1>
        <p className="text-sm text-slate-600 mt-1">
          Active security controls, human-in-the-loop queue, alerts, and recent audit activity.
        </p>
      </div>

      {error && (
        <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Pending Human Reviews</div>
          <div className="text-2xl font-bold mt-1 text-amber-700">{queueCount}</div>
          <Link to="/review" className="text-xs text-indigo-600 hover:underline mt-1 inline-block">
            Open Review Queue →
          </Link>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Verification Failures</div>
          <div className="text-2xl font-bold mt-1 text-slate-900">
            {metrics?.verification_failures ?? 0}
          </div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Active Security / Ops Alerts</div>
          <div className="text-2xl font-bold mt-1 text-rose-700">{alerts.length}</div>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Lock className="w-4 h-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">Active Security &amp; Guardrail Controls</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {CONTROLS.map((c) => (
            <div key={c.name} className="rounded-lg border border-slate-200 p-3 flex items-start gap-2.5 text-xs">
              <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-slate-900">{c.name}</div>
                <div className="text-slate-600 mt-0.5">{c.detail}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-slate-600" />
            <h2 className="text-sm font-semibold text-slate-900">Recent Audit Events</h2>
          </div>
          <Link to="/audit" className="text-xs text-indigo-600 hover:underline">
            View all →
          </Link>
        </div>
        {audits.length === 0 ? (
          <div className="text-xs text-slate-500">No audit events recorded yet.</div>
        ) : (
          <div className="divide-y divide-slate-100 text-xs">
            {audits.map((ev) => (
              <div key={ev.audit_id} className="py-2 flex justify-between gap-4">
                <div>
                  <span className="font-semibold text-slate-900">{ev.action}</span>{" "}
                  <span className="text-slate-500">by {ev.actor_id} ({ev.actor_role})</span>
                </div>
                <div className="font-mono text-slate-400">{ev.trace_id || "—"}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}