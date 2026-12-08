import { useEffect, useState } from "react";
import { listAuditEvents } from "../api/governance";

export default function AuditPage() {
  const [events, setEvents] = useState([]);
  const [action, setAction] = useState("");
  const [error, setError] = useState("");

  async function load(filter = action) {
    setError("");
    try {
      setEvents(await listAuditEvents(filter.trim()));
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    load("");
  }, []);

  return (
    <div className="max-w-6xl space-y-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Audit History</h1>
          <p className="text-sm text-slate-600 mt-1">
            Immutable log of uploads, review decisions, and trace IDs.
          </p>
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            value={action}
            onChange={(e) => setAction(e.target.value)}
            placeholder="Filter action (e.g. review_decided)"
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs bg-white"
          />
          <button
            onClick={() => load(action)}
            className="px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium"
          >
            Filter
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        {events.length === 0 ? (
          <div className="p-6 text-sm text-slate-500">No audit events recorded yet.</div>
        ) : (
          <table className="w-full text-xs">
            <thead className="bg-slate-50 text-left text-slate-500">
              <tr>
                <th className="px-4 py-3">Time</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Resource</th>
                <th className="px-4 py-3">Trace ID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {events.map((ev) => (
                <tr key={ev.audit_id}>
                  <td className="px-4 py-3 text-slate-500">
                    {new Date(ev.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-3 font-semibold text-slate-900">{ev.action}</td>
                  <td className="px-4 py-3">
                    {ev.actor_id} ({ev.actor_role})
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-600">
                    {ev.resource_type}: {ev.resource_id}
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-500">{ev.trace_id || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}