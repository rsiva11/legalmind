import {
  Activity, ArrowRight, BookOpen, Check, Circle, Clock3, FileSearch,
  FileText, Fingerprint, Loader2, Scale, ShieldAlert, ShieldCheck,
  Workflow, X,
} from "lucide-react";

import "./live-agent-pipeline.css";

const STAGES = Object.freeze({
  preparation: { label: "Evidence & rules", icon: FileSearch },
  contract: { label: "Contract agent", icon: FileText },
  research: { label: "Research agent", icon: BookOpen },
  compliance: { label: "Compliance agent", icon: Scale },
  risk: { label: "Risk agent", icon: ShieldAlert },
  verification: { label: "Verification", icon: Fingerprint },
  verified_evaluation: { label: "Verified evaluation", icon: ShieldCheck },
  summary: { label: "Summary agent", icon: FileText },
  final_screening: { label: "Final screening", icon: ShieldCheck },
});

// The grouped agents actually execute concurrently in _full_analysis.
const GROUPS = Object.freeze([
  ["preparation"], ["contract"], ["research", "compliance", "risk"],
  ["verification"], ["verified_evaluation"], ["summary"], ["final_screening"],
]);

const STATES = Object.freeze({
  pending: { label: "Waiting", icon: Clock3 },
  running: { label: "Working", icon: Loader2 },
  completed: { label: "Completed", icon: Check },
  failed: { label: "Failed", icon: X },
  skipped: { label: "Skipped", icon: Circle },
  interrupted: { label: "Interrupted", icon: X },
  not_run: { label: "Not run", icon: Circle },
  unknown: { label: "Not reported", icon: Circle },
});

function durationText(record) {
  if (!record?.started_at || !record?.finished_at) return null;
  const seconds = (Date.parse(record.finished_at) - Date.parse(record.started_at)) / 1000;
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
}

function stageStatus(record, jobStatus) {
  if (Object.prototype.hasOwnProperty.call(STATES, record?.status)) return record.status;
  return jobStatus === "queued" ? "pending" : "unknown";
}

function AgentNode({ id, record, jobStatus }) {
  const { label, icon: AgentIcon } = STAGES[id];
  const status = stageStatus(record, jobStatus);
  const { label: statusLabel, icon: StatusIcon } = STATES[status];
  const duration = durationText(record);

  return (
    <li className="lm-live-agent" data-state={status}>
      <div className="lm-live-agent-node" aria-hidden="true">
        <AgentIcon size={23} strokeWidth={1.8} />
        <span className="lm-live-agent-state-icon">
          <StatusIcon size={13} strokeWidth={2.5} />
        </span>
      </div>
      <span className="lm-live-agent-name">{label}</span>
      <span className="lm-live-agent-status">{statusLabel}</span>
      {duration && <span className="lm-live-agent-duration">{duration}</span>}
    </li>
  );
}

function releaseMessage(result, snapshot, records) {
  if (!result) return "Retrieving the analysis status…";
  if (result.status === "pending_review") return "Analysis processed; awaiting human review. The report remains restricted.";
  if (result.status === "rejected") return "The report was not approved for release.";
  if (result.status === "released") return "Report released.";
  if (snapshot?.job_status === "timed_out") return "Analysis reached its execution time limit.";
  if (result.status === "failed") return "Analysis could not complete. See the status notice below.";
  if (snapshot?.job_status === "queued") return "Queued for an available workflow worker.";
  if (!records.length) return "The server has not reported individual agent status yet.";
  const active = records.filter((item) => item.status === "running");
  if (active.length) return `Working: ${active.map((item) => STAGES[item.stage_id].label).join(", ")}`;
  return "Waiting for the next server update or final report processing.";
}

export default function LiveAgentPipeline({ result = null }) {
  const snapshot = result?.progress;
  const jobStatus = snapshot?.job_status;
  const records = Array.isArray(snapshot?.stages)
    ? snapshot.stages.filter((item) => item && Object.prototype.hasOwnProperty.call(STAGES, item.stage_id))
    : [];
  const byId = new Map(records.map((item) => [item.stage_id, item]));
  const unique = [...byId.values()];
  const completed = unique.filter((item) => item.status === "completed").length;
  const enabled = unique.filter((item) => item.status !== "skipped").length;
  const active = unique.some((item) => item.status === "running");
  const processing = !result || result.status === "running";

  return (
    <section className="lm-live-pipeline" aria-label="Contract analysis agent orchestration">
      <header className="lm-live-pipeline-header">
        <div className="lm-live-pipeline-heading">
          <span className="lm-live-pipeline-icon"><Workflow size={20} aria-hidden="true" /></span>
          <div>
            <h3>Live agent orchestration</h3>
            <p>Server-reported execution stages</p>
          </div>
        </div>
        {enabled > 0 && <span className="lm-live-pipeline-count">{completed}/{enabled} stages completed</span>}
      </header>

      <div className="lm-live-pipeline-scroll" tabIndex={0} role="region" aria-label="Horizontal agent pipeline; scroll to view all stages">
        <div className="lm-live-pipeline-flow">
          {GROUPS.map((group, index) => {
            const statuses = group.map((id) => stageStatus(byId.get(id), jobStatus));
            const nextStarted = GROUPS[index + 1]?.some((id) =>
              ["running", "completed", "failed", "interrupted"].includes(stageStatus(byId.get(id), jobStatus))
            );
            const finished = statuses.every((s) => s === "completed" || s === "skipped") || nextStarted;
            const executing = statuses.includes("running");
            return (
              <div className="lm-live-pipeline-segment" key={group[0]}>
                <div className="lm-live-agent-group" data-parallel={group.length > 1}>
                  <div className="lm-live-group-label">{group.length > 1 ? "Parallel agents" : `Stage ${index + 1}`}</div>
                  <ul className="lm-live-agent-list">
                    {group.map((id) => <AgentNode key={id} id={id} record={byId.get(id)} jobStatus={jobStatus} />)}
                  </ul>
                </div>
                {index < GROUPS.length - 1 && (
                  <div className="lm-live-connector" data-state={finished ? "completed" : executing ? "running" : "pending"} aria-hidden="true">
                    <span /><ArrowRight size={15} strokeWidth={2} />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      <div className="lm-live-pipeline-message" role="status" aria-live="polite" aria-atomic="true">
        {processing ? <Loader2 className={active || !result || jobStatus === "running" ? "lm-live-spin" : ""} size={17} aria-hidden="true" /> : <Activity size={17} aria-hidden="true" />}
        <span>{releaseMessage(result, snapshot, unique)}</span>
      </div>
      <p className="lm-live-pipeline-note">Agent completion tracks execution, not verification success or report approval. Parallel stages may overlap.</p>
    </section>
  );
}
