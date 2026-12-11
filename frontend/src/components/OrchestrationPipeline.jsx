
import { useId, useState } from "react";

import {
  Activity,
  AlertCircle,
  BookOpen,
  BrainCircuit,
  CheckCircle2,
  ChevronDown,
  Clock3,
  Coins,
  Cpu,
  Database,
  FileSearch,
  FileText,
  Fingerprint,
  GitBranch,
  Layers3,
  Scale,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Workflow,
  XCircle,
} from "lucide-react";

const AGENTS = {
  contract: {
    label: "Contract agent",
    description:
      "Contract facts, clauses and obligations",
    icon: FileSearch,
    color: "#ff7300",
  },

  research: {
    label: "Research agent",
    description:
      "Applicable statutory knowledge",
    icon: BookOpen,
    color: "#38bdf8",
  },

  risk: {
    label: "Risk agent",
    description:
      "Contractual risk assessment",
    icon: ShieldAlert,
    color: "#f87171",
  },

  compliance: {
    label: "Compliance agent",
    description:
      "Policy and legal rule evaluation",
    icon: Scale,
    color: "#a78bfa",
  },

  verification: {
    label: "Verification gate",
    description:
      "Evidence and claim validation",
    icon: Fingerprint,
    color: "#34d399",
  },

  summary: {
    label: "Summary agent",
    description:
      "Released analysis synthesis",
    icon: FileText,
    color: "#fbbf24",
  },

  legal_assistant: {
    label: "Legal assistant",
    description:
      "Legal question processing",
    icon: BrainCircuit,
    color: "#38bdf8",
  },

  document_qa: {
    label: "Document QA",
    description:
      "Document-grounded answers",
    icon: FileSearch,
    color: "#a78bfa",
  },

  retrieval: {
    label: "Evidence retrieval",
    description:
      "Relevant document context retrieval",
    icon: Database,
    color: "#22d3ee",
  },

  verified_evaluation: {
    label: "Verified evaluation",
    description:
      "Reassessment using verified evidence",
    icon: ShieldCheck,
    color: "#34d399",
  },
};

const FULL_ANALYSIS_STAGES = [
  ["contract"],
  ["research", "risk", "compliance"],
  ["verification"],
  ["verified_evaluation"],
  ["summary"],
];

function humanize(value) {
  return String(value ?? "Unknown")
    .replaceAll("_", " ");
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
    : parsed.toLocaleString();
}

function formatDuration(value) {
  const parsed = numeric(value);

  if (parsed === null) return "—";

  if (parsed < 1000) {
    return `${parsed.toFixed(1)} ms`;
  }

  if (parsed < 60000) {
    return `${(parsed / 1000).toFixed(2)} s`;
  }

  const seconds = Math.floor(parsed / 1000);
  const minutes = Math.floor(seconds / 60);

  return `${minutes}m ${seconds % 60}s`;
}

function formatCost(value) {
  const parsed = numeric(value);

  return parsed === null
    ? "—"
    : `$${parsed.toFixed(6)}`;
}

function getAgent(name) {
  if (
    Object.prototype.hasOwnProperty.call(
      AGENTS,
      name
    )
  ) {
    return AGENTS[name];
  }

  return {
    label: humanize(name),
    description: "Workflow execution step",
    icon: Cpu,
    color: "#94a3b8",
  };
}

function getStatus(status) {
  if (status === "ok") {
    return {
      label: "Completed",
      icon: CheckCircle2,
      color: "#34d399",
    };
  }

  if (status === "failed") {
    return {
      label: "Failed",
      icon: XCircle,
      color: "#f87171",
    };
  }

  return {
    label: "Unknown",
    icon: AlertCircle,
    color: "#a1a1aa",
  };
}

function MetricCard({
  icon: Icon,
  label,
  value,
  color,
  description,
}) {
  return (
    <article
      className="group relative overflow-hidden rounded-2xl border border-white/10 bg-white/[0.04] p-4 transition-all duration-300 hover:-translate-y-0.5 hover:bg-white/[0.07] motion-reduce:transform-none motion-reduce:transition-none"
      style={{
        "--metric-color": color,
      }}
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-10 -top-10 h-28 w-28 rounded-full opacity-10 blur-2xl"
        style={{
          backgroundColor: color,
        }}
      />

      <div
        className="relative grid h-10 w-10 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}18`,
        }}
      >
        <Icon
          className="h-5 w-5"
          strokeWidth={1.8}
        />
      </div>

      <p className="relative mt-4 break-words text-2xl font-black tracking-tight text-white tabular-nums">
        {value}
      </p>

      <h3 className="mt-1 text-xs font-semibold text-zinc-300">
        {label}
      </h3>

      {description && (
        <p className="mt-2 text-[11px] leading-relaxed text-zinc-400">
          {description}
        </p>
      )}
    </article>
  );
}

function SectionHeading({
  icon: Icon,
  title,
  description,
  color = "#ff7300",
}) {
  return (
    <div className="flex items-start gap-3">
      <div
        className="grid h-10 w-10 shrink-0 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}18`,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      <div>
        <h3 className="text-sm font-extrabold text-white">
          {title}
        </h3>

        {description && (
          <p className="mt-1 text-xs leading-relaxed text-zinc-400">
            {description}
          </p>
        )}
      </div>
    </div>
  );
}

function AgentCard({
  step,
  index,
}) {
  const agent = getAgent(step.agent);
  const status = getStatus(step.status);

  const AgentIcon = agent.icon;
  const StatusIcon = status.icon;

  return (
    <article
      className="relative min-w-0 overflow-hidden rounded-2xl border bg-[#18181b] p-4 transition-all duration-300 hover:-translate-y-1 hover:shadow-lg motion-safe:animate-page-in motion-reduce:transform-none motion-reduce:transition-none"
      style={{
        borderColor:
          step.status === "failed"
            ? "#7f1d1d"
            : `${agent.color}45`,
        animationDelay:
          `${Math.min(index * 60, 360)}ms`,
      }}
    >
      <div
        aria-hidden="true"
        className="absolute inset-x-0 top-0 h-[2px]"
        style={{
          background:
            `linear-gradient(90deg, transparent, ${agent.color}, transparent)`,
        }}
      />

      <div className="flex items-start justify-between gap-2">
        <div
          className="grid h-11 w-11 shrink-0 place-items-center rounded-xl"
          style={{
            backgroundColor:
              `${agent.color}18`,
            color: agent.color,
          }}
        >
          <AgentIcon className="h-5 w-5" />
        </div>

        <StatusIcon
          className="h-4 w-4 shrink-0"
          style={{ color: status.color }}
          aria-label={status.label}
        />
      </div>

      <h4 className="mt-4 break-words text-sm font-bold capitalize text-white">
        {agent.label}
      </h4>

      <p className="mt-1 min-h-[32px] text-[11px] leading-relaxed text-zinc-400">
        {agent.description}
      </p>

      <div
        className="mt-3 inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[10px] font-bold"
        style={{
          color: status.color,
          backgroundColor:
            `${status.color}15`,
        }}
      >
        <span className="h-1.5 w-1.5 rounded-full bg-current" />

        {status.label}
      </div>

      <div className="mt-4 grid grid-cols-2 gap-2 border-t border-white/10 pt-3">
        <div>
          <p className="text-xs font-bold text-white tabular-nums">
            {formatDuration(step.duration_ms)}
          </p>

          <p className="mt-1 text-[10px] text-zinc-400">
            Duration
          </p>
        </div>

        <div>
          <p className="text-xs font-bold text-white tabular-nums">
            {formatNumber(step.tokens)}
          </p>

          <p className="mt-1 text-[10px] text-zinc-400">
            Tokens
          </p>
        </div>
      </div>

      {step.error_type && (
        <p className="mt-3 break-words rounded-lg bg-red-500/10 p-2 text-[11px] text-red-300">
          {step.error_type}
        </p>
      )}
    </article>
  );
}

function StageConnector() {
  return (
    <div
      aria-hidden="true"
      className="flex h-9 justify-center"
    >
      <div className="relative h-full w-px bg-gradient-to-b from-orange-500/20 via-orange-500 to-orange-500/20">
        <div className="absolute bottom-0 left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-[#ff7300] shadow-[0_0_12px_#ff7300]" />
      </div>
    </div>
  );
}

function AgentTopology({ steps }) {
  const indexedSteps = steps.map(
    (step, index) => ({
      ...step,
      recordIndex: index,
    })
  );

  const isFullAnalysis =
    indexedSteps.some(
      (step) => step.agent === "contract"
    );

  const knownAgents = new Set(
    FULL_ANALYSIS_STAGES.flat()
  );

  const stages = isFullAnalysis
    ? FULL_ANALYSIS_STAGES.map(
        (names) =>
          indexedSteps.filter(
            (step) =>
              names.includes(step.agent)
          )
      ).filter((stage) => stage.length > 0)
    : indexedSteps.map((step) => [step]);

  const additionalSteps = isFullAnalysis
    ? indexedSteps.filter(
        (step) => !knownAgents.has(step.agent)
      )
    : [];

  return (
    <section className="rounded-2xl border border-white/10 bg-black/20 p-4 sm:p-6">
      <SectionHeading
        icon={Workflow}
        title="Agent execution topology"
        description={
          isFullAnalysis
            ? "Logical workflow stages populated from recorded agent results."
            : "Recorded workflow execution steps."
        }
      />

      {steps.length === 0 ? (
        <p className="mt-6 rounded-xl border border-dashed border-white/10 p-6 text-center text-xs text-zinc-400">
          No agent execution records available.
        </p>
      ) : (
        <div className="mx-auto mt-7 max-w-4xl">
          {stages.map((stage, stageIndex) => (
            <div key={stageIndex}>
              {stageIndex > 0 && (
                <StageConnector />
              )}

              <div
                className={`grid gap-3 ${
                  stage.length === 1
                    ? "mx-auto max-w-sm grid-cols-1"
                    : "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3"
                }`}
              >
                {stage.map((step) => (
                  <AgentCard
                    key={step.recordIndex}
                    step={step}
                    index={step.recordIndex}
                  />
                ))}
              </div>
            </div>
          ))}

          {additionalSteps.length > 0 && (
            <div className="mt-7 border-t border-white/10 pt-5">
              <h4 className="mb-3 text-xs font-bold uppercase tracking-wider text-zinc-400">
                Additional recorded steps
              </h4>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {additionalSteps.map((step) => (
                  <AgentCard
                    key={step.recordIndex}
                    step={step}
                    index={step.recordIndex}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <p className="mt-6 text-[11px] leading-relaxed text-zinc-400">
        This diagram represents logical workflow
        stages, not timestamp-based span relationships.
        Actual distributed traces are available
        through the observability workspace.
      </p>
    </section>
  );
}

function ExecutionProfile({ steps }) {
  const durations = steps
    .map((step) => numeric(step.duration_ms))
    .filter((value) => value !== null);

  const maxDuration = Math.max(
    0,
    ...durations
  );

  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <SectionHeading
        icon={Activity}
        title="Agent execution profile"
        description="Recorded duration by execution step"
        color="#38bdf8"
      />

      {steps.length === 0 ? (
        <p className="mt-5 text-xs text-zinc-400">
          No execution durations available.
        </p>
      ) : (
        <div className="mt-6 space-y-5">
          {steps.map((step, index) => {
            const agent = getAgent(step.agent);
            const duration = numeric(
              step.duration_ms
            );

            const percentage =
              duration !== null &&
              maxDuration > 0
                ? Math.min(
                    100,
                    (duration / maxDuration) * 100
                  )
                : 0;

            return (
              <div key={index}>
                <div className="flex items-center justify-between gap-3">
                  <span className="text-xs font-semibold capitalize text-zinc-300">
                    {agent.label}
                  </span>

                  <span className="shrink-0 text-xs font-bold text-white tabular-nums">
                    {formatDuration(duration)}
                  </span>
                </div>

                <div
                  role="img"
                  aria-label={`${agent.label}: ${formatDuration(duration)}`}
                  className="mt-2 h-2 overflow-hidden rounded-full bg-white/[0.06]"
                >
                  <div
                    className="h-full rounded-full transition-[width] duration-700 motion-reduce:transition-none"
                    style={{
                      width: `${percentage}%`,
                      background:
                        `linear-gradient(90deg, ${agent.color}80, ${agent.color})`,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}

      <p className="mt-5 border-t border-white/10 pt-4 text-[11px] leading-relaxed text-zinc-400">
        Bars are relative to the longest recorded
        step. Concurrent execution means individual
        durations may overlap.
      </p>
    </section>
  );
}

function VerificationPanel({
  verification,
}) {
  const counts =
    verification?.counts &&
    typeof verification.counts === "object"
      ? Object.entries(verification.counts)
      : [];

  const result =
    verification?.result || "unavailable";

  const passed =
    ["pass", "passed"].includes(result) &&
    verification?.semantic_checked === true;

  const failed =
    ["fail", "failed"].includes(result);

  const color = passed
    ? "#34d399"
    : failed
      ? "#f87171"
      : "#fbbf24";

  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <SectionHeading
        icon={ShieldCheck}
        title="Verification intelligence"
        description="Evidence-grounding and validation results"
        color="#34d399"
      />

      {!verification ? (
        <p className="mt-6 text-xs text-zinc-400">
          Verification metadata was not returned.
        </p>
      ) : (
        <>
          <div
            className="mt-5 rounded-xl border p-4"
            style={{
              backgroundColor: `${color}0d`,
              borderColor: `${color}30`,
            }}
          >
            <p className="text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Verification result
            </p>

            <p
              className="mt-2 text-xl font-black capitalize"
              style={{ color }}
            >
              {humanize(result)}
            </p>

            <p className="mt-2 text-xs text-zinc-300">
              Semantic verification:{" "}
              {verification.semantic_checked
                ? "Performed"
                : "Not performed"}
            </p>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3">
            {counts.map(([name, value]) => (
              <div
                key={name}
                className="rounded-xl border border-white/10 bg-black/20 p-3"
              >
                <p className="text-xl font-black text-white tabular-nums">
                  {formatNumber(value)}
                </p>

                <p className="mt-1 text-[11px] capitalize text-zinc-400">
                  {humanize(name)}
                </p>
              </div>
            ))}

            <div className="rounded-xl border border-amber-500/20 bg-amber-500/[0.05] p-3">
              <p className="text-xl font-black text-amber-300 tabular-nums">
                {formatNumber(
                  verification.withheld_count
                )}
              </p>

              <p className="mt-1 text-[11px] text-zinc-400">
                Withheld findings
              </p>
            </div>
          </div>

          {Array.isArray(
            verification.issue_codes
          ) &&
            verification.issue_codes.length > 0 && (
              <div className="mt-4 rounded-xl border border-amber-500/20 bg-amber-500/[0.05] p-3">
                <h4 className="text-xs font-bold text-amber-300">
                  Verification issues
                </h4>

                <ul className="mt-3 space-y-2">
                  {verification.issue_codes.map(
                    (code, index) => (
                      <li
                        key={index}
                        className="flex items-start gap-2 text-[11px] text-zinc-300"
                      >
                        <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />

                        <span className="break-words">
                          {humanize(code)}
                        </span>
                      </li>
                    )
                  )}
                </ul>
              </div>
            )}
        </>
      )}
    </section>
  );
}

function GuardrailPanel({
  blocks,
  flags,
  needsReview,
  reviewReasons,
}) {
  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <SectionHeading
        icon={Shield}
        title="Safety and governance"
        description="Recorded guardrail and review signals"
        color="#a78bfa"
      />

      <div className="mt-5 grid grid-cols-2 gap-3">
        <div className="rounded-xl border border-red-500/20 bg-red-500/[0.05] p-4">
          <ShieldAlert className="h-5 w-5 text-red-400" />

          <p className="mt-3 text-2xl font-black text-red-300 tabular-nums">
            {formatNumber(blocks)}
          </p>

          <p className="mt-1 text-xs text-zinc-400">
            Guardrail blocks
          </p>
        </div>

        <div className="rounded-xl border border-amber-500/20 bg-amber-500/[0.05] p-4">
          <AlertCircle className="h-5 w-5 text-amber-400" />

          <p className="mt-3 text-2xl font-black text-amber-300 tabular-nums">
            {formatNumber(flags)}
          </p>

          <p className="mt-1 text-xs text-zinc-400">
            Guardrail flags
          </p>
        </div>
      </div>

      <div className="mt-4 rounded-xl border border-white/10 bg-black/20 p-4">
        <div className="flex items-center gap-2">
          <GitBranch className="h-4 w-4 text-violet-400" />

          <h4 className="text-xs font-bold text-white">
            Human-review requirement
          </h4>
        </div>

        <p className="mt-3 text-sm font-semibold text-zinc-200">
          {needsReview === true
            ? "Review required during execution"
            : needsReview === false
              ? "No review requirement reported"
              : "Review requirement unavailable"}
        </p>

        {reviewReasons.length > 0 && (
          <ul className="mt-3 list-disc space-y-2 pl-4 text-xs leading-relaxed text-zinc-400">
            {reviewReasons.map(
              (reason, index) => (
                <li key={index}>
                  {reason}
                </li>
              )
            )}
          </ul>
        )}

        <p className="mt-3 text-[11px] leading-relaxed text-zinc-400">
          Current report release status is
          determined separately by the server.
        </p>
      </div>
    </section>
  );
}

function LegalReferences({
  references,
}) {
  return (
    <section className="rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <SectionHeading
        icon={BookOpen}
        title="Statutory knowledge references"
        description="Legal sources returned by the workflow"
        color="#fbbf24"
      />

      {references.length === 0 ? (
        <p className="mt-5 text-xs text-zinc-400">
          No statutory references were returned.
        </p>
      ) : (
        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          {references.map((reference, index) => (
            <article
              key={index}
              className="flex min-w-0 items-start gap-3 rounded-xl border border-white/10 bg-black/20 p-4 transition-colors hover:border-orange-500/40"
            >
              <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-orange-500/10 text-orange-400">
                <BookOpen className="h-4 w-4" />
              </div>

              <div className="min-w-0">
                <h4 className="break-words text-xs font-bold leading-relaxed text-white">
                  {reference.source_title ||
                    "Statutory reference"}
                </h4>

                <p className="mt-2 text-[11px] text-zinc-400">
                  {reference.page_number != null
                    ? `Page ${reference.page_number}`
                    : "Page not specified"}
                </p>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function ExecutionTable({ steps }) {
  const [expanded, setExpanded] =
    useState(false);

  const contentId = useId();

  return (
    <section className="overflow-hidden rounded-2xl border border-white/10 bg-white/[0.03]">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={contentId}
        onClick={() =>
          setExpanded((previous) => !previous)
        }
        className="flex w-full items-center justify-between gap-4 p-5 text-left transition-colors hover:bg-white/[0.03]"
      >
        <SectionHeading
          icon={Layers3}
          title="Detailed execution records"
          description={`${steps.length} recorded steps`}
        />

        <ChevronDown
          className={`h-5 w-5 shrink-0 text-zinc-400 transition-transform motion-reduce:transition-none ${
            expanded ? "rotate-180" : ""
          }`}
        />
      </button>

      <div
        id={contentId}
        hidden={!expanded}
        className="overflow-x-auto border-t border-white/10"
      >
        <table className="w-full min-w-[620px] text-left text-xs">
          <thead className="bg-white/[0.03] text-[10px] uppercase tracking-wider text-zinc-400">
            <tr>
              {[
                "Step",
                "Agent",
                "Status",
                "Duration",
                "LLM calls",
                "Tokens",
              ].map((heading) => (
                <th
                  key={heading}
                  scope="col"
                  className="px-4 py-4 font-bold"
                >
                  {heading}
                </th>
              ))}
            </tr>
          </thead>

          <tbody className="divide-y divide-white/10">
            {steps.map((step, index) => {
              const agent = getAgent(step.agent);
              const status = getStatus(step.status);

              return (
                <tr
                  key={index}
                  className="text-zinc-300 transition-colors hover:bg-white/[0.03]"
                >
                  <td className="px-4 py-4 font-mono">
                    {String(index + 1).padStart(
                      2,
                      "0"
                    )}
                  </td>

                  <td className="px-4 py-4 font-semibold capitalize text-white">
                    {agent.label}
                  </td>

                  <td
                    className="px-4 py-4 font-semibold"
                    style={{ color: status.color }}
                  >
                    {status.label}
                  </td>

                  <td className="whitespace-nowrap px-4 py-4 tabular-nums">
                    {formatDuration(
                      step.duration_ms
                    )}
                  </td>

                  <td className="px-4 py-4 tabular-nums">
                    {formatNumber(step.llm_calls)}
                  </td>

                  <td className="px-4 py-4 tabular-nums">
                    {formatNumber(step.tokens)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {!steps.length && (
          <p className="p-5 text-center text-xs text-zinc-400">
            No execution records available.
          </p>
        )}
      </div>
    </section>
  );
}

export default function OrchestrationPipeline({
  orchestration,
}) {
  if (
    !orchestration ||
    typeof orchestration !== "object"
  ) {
    return null;
  }

  const steps = Array.isArray(
    orchestration.steps
  )
    ? orchestration.steps.filter(
        (step) =>
          step &&
          typeof step === "object"
      )
    : [];

  const references = Array.isArray(
    orchestration.legal_references
  )
    ? orchestration.legal_references.filter(
        (reference) =>
          reference &&
          typeof reference === "object"
      )
    : [];

  const reviewReasons = Array.isArray(
    orchestration.review_reasons
  )
    ? orchestration.review_reasons.filter(
        (reason) =>
          typeof reason === "string"
      )
    : [];

  const successful = steps.filter(
    (step) => step.status === "ok"
  ).length;

  const failed = steps.filter(
    (step) => step.status === "failed"
  ).length;

  const metrics = [
    {
      icon: Clock3,
      label: "Execution duration",
      value: formatDuration(
        orchestration.duration_ms
      ),
      color: "#ff7300",
      description: "Server-reported workflow duration",
    },
    {
      icon: BrainCircuit,
      label: "LLM calls",
      value: formatNumber(
        orchestration.total_llm_calls
      ),
      color: "#a78bfa",
      description: "Recorded model invocations",
    },
    {
      icon: Database,
      label: "Tokens consumed",
      value: formatNumber(
        orchestration.total_tokens
      ),
      color: "#38bdf8",
      description: "Recorded token usage",
    },
    {
      icon: Coins,
      label: "Estimated cost",
      value: formatCost(
        orchestration.estimated_cost_usd
      ),
      color: "#34d399",
      description: "Estimated model cost in USD",
    },
  ];

  return (
    <section className="relative isolate overflow-hidden rounded-[28px] border border-zinc-800 bg-[#09090b] text-white shadow-xl motion-safe:animate-page-in">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-24 -z-10 h-80 w-80 rounded-full bg-orange-500/10 blur-[100px]"
      />

      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-24 -left-24 -z-10 h-72 w-72 rounded-full bg-violet-500/10 blur-[100px]"
      />

      <div className="space-y-6 p-5 sm:p-7">
        <header className="flex flex-wrap items-start justify-between gap-5">
          <div className="flex min-w-0 items-start gap-4">
            <div className="relative grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-[#ff7300] text-black shadow-lg shadow-orange-500/20">
              <Cpu
                className="h-7 w-7"
                strokeWidth={1.8}
              />

              <span
                aria-hidden="true"
                className="absolute -right-1 -top-1 h-3 w-3 rounded-full border-2 border-black bg-orange-300"
              />
            </div>

            <div className="min-w-0">
              <p className="text-[10px] font-black uppercase tracking-[0.18em] text-orange-400">
                LegalMind intelligence engine
              </p>

              <h2 className="mt-2 text-xl font-black tracking-tight sm:text-2xl">
                Multi-agent orchestration
              </h2>

              <p className="mt-2 text-xs leading-relaxed text-zinc-400">
                Execution metrics, agent outcomes
                and verification intelligence.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald-500/20 bg-emerald-500/10 px-3 py-1.5 text-[11px] font-bold text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {successful} successful
            </span>

            {failed > 0 && (
              <span className="inline-flex items-center gap-2 rounded-full border border-red-500/20 bg-red-500/10 px-3 py-1.5 text-[11px] font-bold text-red-300">
                <XCircle className="h-3.5 w-3.5" />
                {failed} failed
              </span>
            )}
          </div>
        </header>

        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          {metrics.map((metric) => (
            <MetricCard
              key={metric.label}
              {...metric}
            />
          ))}
        </div>

        <AgentTopology steps={steps} />

        <div className="grid items-start gap-5 xl:grid-cols-2">
          <ExecutionProfile steps={steps} />

          <VerificationPanel
            verification={
              orchestration.verification
            }
          />
        </div>

        <GuardrailPanel
          blocks={
            orchestration.guardrail_blocks
          }
          flags={
            orchestration.guardrail_flags
          }
          needsReview={
            orchestration.needs_human_review
          }
          reviewReasons={reviewReasons}
        />

        <LegalReferences
          references={references}
        />

        <ExecutionTable steps={steps} />

        <footer className="flex items-start gap-3 border-t border-white/10 pt-5">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />

          <p className="text-[11px] leading-relaxed text-zinc-400">
            Execution statistics reflect
            server-reported metadata. Successful
            agent execution does not independently
            establish legal correctness or authorize
            report release.
          </p>
        </footer>
      </div>
    </section>
  );
}
