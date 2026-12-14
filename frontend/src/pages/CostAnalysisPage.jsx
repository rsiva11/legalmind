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
  ArrowDown,
  ArrowUpDown,
  BarChart3,
  Calculator,
  CheckCircle2,
  Clock3,
  Cpu,
  Database,
  DollarSign,
  Download,
  IndianRupee,
  Info,
  Layers3,
  LockKeyhole,
  RefreshCw,
  Search,
  Wallet,
  Workflow,
  X,
  Zap,
} from "lucide-react";

import { getObsCosts } from "../api/governance";
import { useAuth } from "../context/AuthContext";

const CONFIGURED_RATE = Number(
  import.meta.env.VITE_USD_INR_RATE
);

const USD_INR =
  Number.isFinite(CONFIGURED_RATE) &&
  CONFIGURED_RATE > 0
    ? CONFIGURED_RATE
    : null;

const COLORS = [
  "#b8ff5d",
  "#8b5cf6",
  "#0ea5e9",
  "#10b981",
  "#f59e0b",
  "#ec4899",
  "#6366f1",
  "#14b8a6",
];

function numeric(value) {
  if (
    value === null ||
    value === undefined ||
    value === "" ||
    typeof value === "boolean"
  ) {
    return null;
  }

  const parsed = Number(value);

  return Number.isFinite(parsed) &&
    parsed >= 0
    ? parsed
    : null;
}

function number(value) {
  const parsed = numeric(value);

  return parsed === null
    ? "—"
    : parsed.toLocaleString("en-IN", {
        maximumFractionDigits: 2,
      });
}

function money(value, currency = "USD") {
  const usd = numeric(value);

  if (usd === null) return "—";

  if (currency === "INR" && !USD_INR) {
    return "—";
  }

  const amount =
    currency === "INR"
      ? usd * USD_INR
      : usd;

  return new Intl.NumberFormat(
    currency === "INR" ? "en-IN" : "en-US",
    {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits:
        currency === "INR" ? 4 : 6,
    }
  ).format(amount);
}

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
  const parsed = new Date(
    value || ""
  ).getTime();

  return Number.isFinite(parsed)
    ? parsed
    : 0;
}

function entries(value) {
  return value &&
    typeof value === "object" &&
    !Array.isArray(value)
    ? Object.entries(value)
    : [];
}

function sumKnown(values) {
  if (!values.length) return null;

  const parsed = values.map(numeric);

  if (parsed.some((value) => value === null)) {
    return null;
  }

  return parsed.reduce(
    (total, value) => total + value,
    0
  );
}

function ratio(numerator, denominator) {
  const top = numeric(numerator);
  const bottom = numeric(denominator);

  if (
    top === null ||
    bottom === null ||
    bottom === 0
  ) {
    return null;
  }

  return top / bottom;
}

function percentage(value) {
  return value === null
    ? "—"
    : `${(value * 100).toFixed(1)}%`;
}

function buildAnalytics(costs) {
  const agentCosts = new Map(
    entries(costs?.cost_by_agent_usd)
  );

  const agentTokens = new Map(
    entries(costs?.tokens_by_agent)
  );

  const agentNames = new Set([
    ...agentCosts.keys(),
    ...agentTokens.keys(),
  ]);

  const agents = [...agentNames]
    .map((name) => ({
      name,
      cost: numeric(agentCosts.get(name)),
      tokens: numeric(agentTokens.get(name)),
    }))
    .sort(
      (left, right) =>
        (right.cost ?? -1) -
        (left.cost ?? -1)
    );

  const models = entries(
    costs?.cost_by_model_usd
  )
    .map(([name, cost]) => ({
      name,
      cost: numeric(cost),
    }))
    .sort(
      (left, right) =>
        (right.cost ?? -1) -
        (left.cost ?? -1)
    );

  const jobs = Array.isArray(
    costs?.recent_jobs
  )
    ? costs.recent_jobs
        .filter(
          (job) =>
            job &&
            typeof job === "object"
        )
        .map((job) => ({
          job_id: String(job.job_id || ""),
          workflow: String(
            job.workflow || "unknown"
          ),
          tokens: numeric(job.tokens),
          llm_calls: numeric(job.llm_calls),
          estimated_cost_usd: numeric(
            job.estimated_cost_usd
          ),
          created_at: job.created_at,
          finished_at: job.finished_at,
        }))
    : [];

  const workflows = new Map();

  for (const job of jobs) {
    if (!workflows.has(job.workflow)) {
      workflows.set(job.workflow, []);
    }

    workflows.get(job.workflow).push(job);
  }

  const fallbackWorkflowCosts = [...workflows]
    .map(([name, records]) => ({
      name,
      count: records.length,
      cost: sumKnown(
        records.map(
          (job) => job.estimated_cost_usd
        )
      ),
      tokens: sumKnown(
        records.map((job) => job.tokens)
      ),
    }))
    .sort(
      (left, right) =>
        (right.cost ?? -1) -
        (left.cost ?? -1)
    );

  return {
    agents,
    models,
    jobs,
    workflowCosts: Array.isArray(costs?.workflow_costs) ? [...costs.workflow_costs].sort((a, b) => b.cost - a.cost) : fallbackWorkflowCosts,
    agentTotal: sumKnown(
      agents.map((agent) => agent.cost)
    ),
    recentTotal: sumKnown(
      jobs.map(
        (job) => job.estimated_cost_usd
      )
    ),
  };
}

function EmptyState({
  icon: Icon = BarChart3,
  title,
  description,
}) {
  return (
    <div className="flex min-h-[200px] flex-col items-center justify-center px-5 py-10 text-center">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-orange-50 text-orange-500">
        <Icon className="h-7 w-7" />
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

function SectionHeading({
  icon: Icon,
  title,
  description,
  color = "#b8ff5d",
}) {
  return (
    <header className="flex items-start gap-3">
      <div
        className="grid h-10 w-10 shrink-0 place-items-center rounded-xl"
        style={{
          color,
          backgroundColor: `${color}15`,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      <div className="min-w-0">
        <h2 className="text-lg font-extrabold">
          {title}
        </h2>

        <p className="mt-1 text-xs leading-6 text-slate-500">
          {description}
        </p>
      </div>
    </header>
  );
}

function MetricCard({
  icon: Icon,
  label,
  value,
  description,
  color,
}) {
  return (
    <article className="lm-card-hover relative overflow-hidden p-5">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-10 -top-10 h-28 w-28 rounded-full opacity-10 blur-2xl"
        style={{
          backgroundColor: color,
        }}
      />

      <div
        className="relative grid h-11 w-11 place-items-center rounded-xl"
        style={{
          backgroundColor: `${color}15`,
          color,
        }}
      >
        <Icon className="h-5 w-5" />
      </div>

      <p className="relative mt-4 break-words text-2xl font-black tracking-tight tabular-nums">
        {value}
      </p>

      <p className="mt-2 text-xs font-bold text-slate-700">
        {label}
      </p>

      <p className="mt-1 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </article>
  );
}

function CostHero({ costs, currency }) {
  const averageCost = ratio(
    costs.estimated_cost_usd,
    costs.total_llm_calls
  );

  const metrics = [
    [
      "Total tokens",
      number(costs.total_tokens),
    ],
    [
      "Model calls",
      number(costs.total_llm_calls),
    ],
    [
      "Estimated cost / call",
      money(averageCost, currency),
    ],
  ];

  return (
    <section className="relative isolate overflow-hidden rounded-[28px] border border-zinc-800 bg-[#142019] p-6 text-white shadow-xl sm:p-8">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -right-24 -top-24 -z-10 h-96 w-96 rounded-full bg-orange-500/15 blur-[100px]"
      />

      <div
        aria-hidden="true"
        className="pointer-events-none absolute -bottom-32 left-1/3 -z-10 h-64 w-64 rounded-full bg-violet-600/10 blur-[100px]"
      />

      <div className="flex flex-wrap items-start justify-between gap-5">
        <div className="min-w-0">
          <p className="text-[10px] font-black uppercase tracking-[0.2em] text-orange-400">
            Estimated model expenditure
          </p>

          <p className="mt-4 break-words text-4xl font-black tracking-tight tabular-nums sm:text-5xl">
            {money(
              costs.estimated_cost_usd,
              currency
            )}
          </p>

          <p className="mt-3 text-xs leading-6 text-zinc-400">
            Backend-reported usage estimate.
            Not an invoice or verified provider
            billing amount.
          </p>

          <div className="mt-5 inline-flex max-w-full items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-3 py-2">
            <Cpu className="h-4 w-4 shrink-0 text-orange-400" />

            <span className="break-all text-xs font-semibold text-zinc-300">
              {costs.model || "Model not reported"}
            </span>
          </div>
        </div>

        <div className="motion-safe:animate-float-slow grid h-20 w-20 shrink-0 place-items-center rounded-[24px] border border-orange-400/30 bg-orange-500/10 text-orange-400 sm:h-24 sm:w-24">
          <Wallet className="h-10 w-10" />
        </div>
      </div>

      <div className="mt-8 grid gap-3 border-t border-white/10 pt-6 sm:grid-cols-3">
        {metrics.map(([label, value]) => (
          <div
            key={label}
            className="rounded-2xl border border-white/10 bg-white/[0.04] p-4"
          >
            <p className="break-words text-xl font-black tabular-nums">
              {value}
            </p>

            <p className="mt-2 text-[11px] text-zinc-400">
              {label}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}

function TokenDistribution({ costs }) {
  const input = numeric(
    costs.prompt_tokens
  );

  const output = numeric(
    costs.completion_tokens
  );

  const total =
    input !== null &&
    output !== null
      ? input + output
      : null;

  const inputShare = ratio(input, total);
  const outputShare = ratio(output, total);

  const circumference = 2 * Math.PI * 48;

  const inputLength =
    (inputShare ?? 0) * circumference;

  const outputLength =
    (outputShare ?? 0) * circumference;

  const reportedTotal = numeric(
    costs.total_tokens
  );

  const mismatch =
    total !== null &&
    reportedTotal !== null &&
    total !== reportedTotal;

  return (
    <section className="lm-card min-w-0 p-5 sm:p-6">
      <SectionHeading
        icon={Database}
        title="Token distribution"
        description="Input and output token composition."
        color="#8b5cf6"
      />

      {total === null ? (
        <EmptyState
          icon={Database}
          title="Token breakdown unavailable"
          description="The backend did not return a complete input and output breakdown."
        />
      ) : (
        <>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-7">
            <div className="relative h-44 w-44 shrink-0">
              <svg
                viewBox="0 0 120 120"
                className="h-full w-full"
                role="img"
                aria-label={`Input tokens ${number(input)}; output tokens ${number(output)}`}
              >
                <circle
                  cx="60"
                  cy="60"
                  r="48"
                  fill="none"
                  stroke="#f1f5f9"
                  strokeWidth="13"
                />

                {total > 0 && (
                  <>
                    <circle
                      cx="60"
                      cy="60"
                      r="48"
                      fill="none"
                      stroke="#b8ff5d"
                      strokeWidth="13"
                      strokeDasharray={`${inputLength} ${circumference}`}
                      transform="rotate(-90 60 60)"
                    />

                    <circle
                      cx="60"
                      cy="60"
                      r="48"
                      fill="none"
                      stroke="#8b5cf6"
                      strokeWidth="13"
                      strokeDasharray={`${outputLength} ${circumference}`}
                      strokeDashoffset={-inputLength}
                      transform="rotate(-90 60 60)"
                    />
                  </>
                )}
              </svg>

              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-6 text-center">
                <p className="text-xl font-black tabular-nums">
                  {new Intl.NumberFormat(
                    "en-IN",
                    {
                      notation: "compact",
                      maximumFractionDigits: 1,
                    }
                  ).format(total)}
                </p>

                <p className="mt-1 text-[10px] text-slate-500">
                  Breakdown tokens
                </p>
              </div>
            </div>

            <div className="min-w-[160px] flex-1 space-y-4">
              {[
                {
                  label: "Input tokens",
                  value: input,
                  share: inputShare,
                  color: "#b8ff5d",
                },
                {
                  label: "Output tokens",
                  value: output,
                  share: outputShare,
                  color: "#8b5cf6",
                },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-xl border border-slate-200 p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{
                          backgroundColor:
                            item.color,
                        }}
                      />

                      <span className="text-xs font-semibold text-slate-600">
                        {item.label}
                      </span>
                    </div>

                    <span className="text-xs font-bold">
                      {percentage(item.share)}
                    </span>
                  </div>

                  <p className="mt-3 text-xl font-black tabular-nums">
                    {number(item.value)}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {mismatch && (
            <div className="mt-5 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />

              <p>
                Input and output tokens sum to{" "}
                {number(total)}, while the
                reported total is{" "}
                {number(reportedTotal)}.
                These backend values may represent
                different aggregation scopes.
              </p>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function AgentCosts({
  agents,
  total,
  currency,
}) {
  const [mode, setMode] = useState("cost");

  const sorted = useMemo(
    () =>
      [...agents].sort(
        (left, right) =>
          (right[mode] ?? -1) -
          (left[mode] ?? -1)
      ),
    [agents, mode]
  );

  const maximum = sorted.reduce(
    (value, agent) =>
      Math.max(value, agent[mode] ?? 0),
    0
  );

  return (
    <section className="lm-card min-w-0 p-5 sm:p-6">
      <SectionHeading
        icon={Workflow}
        title="Agent resource utilization"
        description="Estimated expenditure and token usage by specialized agent."
      />

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <div className="rounded-xl bg-slate-100 p-1">
          {[
            ["cost", "Cost"],
            ["tokens", "Tokens"],
          ].map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={mode === id}
              onClick={() => setMode(id)}
              className={`rounded-lg px-4 py-2 text-xs font-bold transition-colors ${
                mode === id
                  ? "bg-black text-[#b8ff5d] shadow-sm"
                  : "text-slate-500 hover:text-black"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="text-right">
          <p className="text-[10px] text-slate-500">
            Loaded agent cost
          </p>

          <p className="mt-1 text-sm font-black">
            {money(total, currency)}
          </p>
        </div>
      </div>

      {!agents.length ? (
        <EmptyState
          icon={Workflow}
          title="No agent usage records"
          description="Completed workflows will populate this breakdown when usage data is available."
        />
      ) : (
        <div className="mt-6 max-h-[540px] space-y-5 overflow-y-auto pr-1">
          {sorted.map((agent, index) => {
            const value = agent[mode];

            const width =
              maximum > 0 &&
              value !== null
                ? (value / maximum) * 100
                : 0;

            const color =
              COLORS[index % COLORS.length];

            return (
              <article key={agent.name}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      className="h-2.5 w-2.5 shrink-0 rounded-full"
                      style={{
                        backgroundColor: color,
                      }}
                    />

                    <h3 className="break-words text-xs font-extrabold capitalize">
                      {pretty(agent.name)}
                    </h3>
                  </div>

                  <span className="text-xs font-bold tabular-nums">
                    {mode === "cost"
                      ? money(value, currency)
                      : `${number(value)} tokens`}
                  </span>
                </div>

                <div
                  role="img"
                  aria-label={`${pretty(agent.name)}: ${
                    mode === "cost"
                      ? money(value, currency)
                      : number(value)
                  }`}
                  className="mt-3 h-2.5 overflow-hidden rounded-full bg-slate-100"
                >
                  <div
                    className="h-full rounded-full transition-[width] duration-700 motion-reduce:transition-none"
                    style={{
                      width: `${width}%`,
                      backgroundColor: color,
                    }}
                  />
                </div>

                <div className="mt-2 flex flex-wrap justify-between gap-2 text-[10px] text-slate-500">
                  <span>
                    {number(agent.tokens)} tokens
                  </span>

                  <span>
                    {percentage(
                      ratio(agent.cost, total)
                    )}{" "}
                    of loaded agent cost
                  </span>
                </div>
              </article>
            );
          })}
        </div>
      )}

      <p className="mt-6 border-t border-slate-100 pt-4 text-[11px] leading-6 text-slate-500">
        Agent estimates use the backend's
        historical job sample. They may not
        reconcile with the overall runtime
        expenditure.
      </p>
    </section>
  );
}

function ModelCosts({ models, currency }) {
  const total = sumKnown(
    models.map((model) => model.cost)
  );

  return (
    <section className="lm-card min-w-0 p-5 sm:p-6">
      <SectionHeading
        icon={Cpu}
        title="Model expenditure"
        description="Estimated cost grouped by language model."
        color="#0ea5e9"
      />

      {!models.length ? (
        <EmptyState
          icon={Cpu}
          title="No model cost records"
          description="Model usage estimates have not been returned."
        />
      ) : (
        <div className="mt-5 space-y-3">
          {models.map((model, index) => {
            const share = ratio(
              model.cost,
              total
            );

            const color =
              COLORS[index % COLORS.length];

            return (
              <article
                key={model.name}
                className="rounded-2xl border border-slate-200 p-4 transition-colors hover:border-orange-200"
              >
                <div className="flex items-start gap-3">
                  <div
                    className="grid h-10 w-10 shrink-0 place-items-center rounded-xl"
                    style={{
                      backgroundColor: `${color}15`,
                      color,
                    }}
                  >
                    <Cpu className="h-5 w-5" />
                  </div>

                  <div className="min-w-0 flex-1">
                    <p className="break-all text-xs font-extrabold">
                      {model.name}
                    </p>

                    <p className="mt-2 text-[11px] text-slate-500">
                      {percentage(share)} of
                      reported model cost
                    </p>
                  </div>

                  <p className="shrink-0 text-sm font-black tabular-nums">
                    {money(
                      model.cost,
                      currency
                    )}
                  </p>
                </div>

                <div className="mt-4 h-2 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full transition-[width] duration-700 motion-reduce:transition-none"
                    style={{
                      width:
                        `${(share ?? 0) * 100}%`,
                      backgroundColor: color,
                    }}
                  />
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

function WorkflowCosts({
  workflows,
  currency,
}) {
  const total = sumKnown(
    workflows.map(
      (workflow) => workflow.cost
    )
  );

  return (
    <section className="lm-card min-w-0 p-5 sm:p-6">
      <SectionHeading
        icon={Layers3}
        title="Workflow expenditure"
        description="Grouped from all recorded terminal jobs in the selected time window."
        color="#10b981"
      />

      {!workflows.length ? (
        <EmptyState
          icon={Layers3}
          title="No workflow cost records"
          description="Complete a workflow to generate usage records."
        />
      ) : (
        <div className="mt-5 space-y-4">
          {workflows.map(
            (workflow, index) => {
              const share = ratio(
                workflow.cost,
                total
              );

              return (
                <article
                  key={workflow.name}
                  className="rounded-2xl border border-slate-200 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-extrabold capitalize">
                      {pretty(workflow.name)}
                    </h3>

                    <p className="text-sm font-black tabular-nums">
                      {money(
                        workflow.cost,
                        currency
                      )}
                    </p>
                  </div>

                  <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full transition-[width] duration-700 motion-reduce:transition-none"
                      style={{
                        width:
                          `${(share ?? 0) * 100}%`,
                        backgroundColor:
                          COLORS[
                            index % COLORS.length
                          ],
                      }}
                    />
                  </div>

                  <div className="mt-3 flex flex-wrap justify-between gap-2 text-[11px] text-slate-500">
                    <span>
                      {number(workflow.count)} jobs
                    </span>

                    <span>
                      {number(workflow.tokens)} tokens
                    </span>
                  </div>

                  <p className="mt-3 border-t border-slate-100 pt-3 text-[11px] text-slate-500">
                    Average estimated job cost:{" "}
                    <strong className="text-zinc-900">
                      {money(
                        ratio(
                          workflow.cost,
                          workflow.count
                        ),
                        currency
                      )}
                    </strong>
                  </p>
                </article>
              );
            }
          )}
        </div>
      )}
    </section>
  );
}

function csvCell(value) {
  let text =
    value === null ||
    value === undefined
      ? ""
      : String(value);

  // Prevent spreadsheet formula injection.
  if (/^[\s\uFEFF]*[=+\-@]/.test(text)) {
    text = `'${text}`;
  }

  return `"${text.replaceAll('"', '""')}"`;
}

function downloadCsv(jobs) {
  const headers = [
    "Job ID",
    "Workflow",
    "Finished at",
    "Model calls",
    "Tokens",
    "Estimated cost USD",
  ];

  const rows = jobs.map((job) => [
    job.job_id,
    job.workflow,
    job.finished_at,
    job.llm_calls,
    job.tokens,
    job.estimated_cost_usd,
  ]);

  const csv = [headers, ...rows]
    .map((row) =>
      row.map(csvCell).join(",")
    )
    .join("\r\n");

  const blob = new Blob(
    ["\uFEFF", csv],
    {
      type: "text/csv;charset=utf-8;",
    }
  );

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");

  try {
    link.href = url;

    link.download =
      `legalmind-costs-${new Date()
        .toISOString()
        .slice(0, 10)}.csv`;

    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      1000
    );
  }
}

function RecentJobs({ jobs, currency }) {
  const [query, setQuery] = useState("");
  const [workflow, setWorkflow] =
    useState("all");

  const [sort, setSort] = useState({
    key: "finished_at",
    descending: true,
  });

  const [exportError, setExportError] =
    useState("");

  const workflowNames = [
    ...new Set(
      jobs.map((job) => job.workflow)
    ),
  ].sort();

  const filtered = useMemo(() => {
    const search = query
      .trim()
      .toLowerCase();

    return jobs
      .filter((job) => {
        const matches =
          !search ||
          [
            job.job_id,
            job.workflow,
            pretty(job.workflow),
          ]
            .join(" ")
            .toLowerCase()
            .includes(search);

        return (
          matches &&
          (
            workflow === "all" ||
            job.workflow === workflow
          )
        );
      })
      .sort((left, right) => {
        const a =
          sort.key === "finished_at"
            ? timestamp(left.finished_at)
            : numeric(left[sort.key]);

        const b =
          sort.key === "finished_at"
            ? timestamp(right.finished_at)
            : numeric(right[sort.key]);

        if (a === null && b === null) {
          return 0;
        }

        if (a === null) return 1;
        if (b === null) return -1;

        return sort.descending
          ? b - a
          : a - b;
      });
  }, [jobs, query, workflow, sort]);

  const total = sumKnown(
    filtered.map(
      (job) => job.estimated_cost_usd
    )
  );

  function changeSort(key) {
    setSort((previous) => ({
      key,
      descending:
        previous.key === key
          ? !previous.descending
          : true,
    }));
  }

  function SortHeader({ label, field }) {
    const selected = sort.key === field;

    return (
      <th
        scope="col"
        aria-sort={
          selected
            ? sort.descending
              ? "descending"
              : "ascending"
            : "none"
        }
        className="whitespace-nowrap px-4 py-4 text-left"
      >
        <button
          type="button"
          onClick={() => changeSort(field)}
          className="inline-flex items-center gap-2 text-xs font-bold text-slate-600 hover:text-orange-600"
        >
          {label}

          {selected ? (
            <ArrowDown
              className={`h-3.5 w-3.5 text-orange-500 ${
                sort.descending
                  ? ""
                  : "rotate-180"
              }`}
            />
          ) : (
            <ArrowUpDown className="h-3.5 w-3.5 text-slate-400" />
          )}
        </button>
      </th>
    );
  }

  function exportRecords() {
    setExportError("");

    try {
      downloadCsv(filtered);
    } catch {
      setExportError(
        "Unable to export the selected cost records."
      );
    }
  }

  return (
    <section className="lm-card min-w-0 overflow-hidden">
      <header className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <SectionHeading
            icon={Activity}
            title="Recent analysis costs"
            description="Inspect estimated resource usage for completed workflows."
          />

          <button
            type="button"
            disabled={!filtered.length}
            onClick={exportRecords}
            className="lm-btn-secondary"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </button>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-[minmax(0,1fr)_220px]">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />

            <input
              type="search"
              aria-label="Search cost records"
              value={query}
              onChange={(event) =>
                setQuery(event.target.value)
              }
              placeholder="Search workflow or job ID..."
              className="lm-input pl-10"
            />
          </div>

          <select
            aria-label="Filter workflow type"
            value={workflow}
            onChange={(event) =>
              setWorkflow(event.target.value)
            }
            className="lm-input"
          >
            <option value="all">
              All workflows
            </option>

            {workflowNames.map((name) => (
              <option
                key={name}
                value={name}
              >
                {pretty(name)}
              </option>
            ))}
          </select>
        </div>

        <div className="mt-4 flex flex-wrap justify-between gap-2 text-xs text-slate-500">
          <span>
            Showing {filtered.length} of{" "}
            {jobs.length} loaded records
          </span>

          <span>
            Filtered estimated cost:{" "}
            <strong className="text-zinc-950">
              {money(total, currency)}
            </strong>
          </span>
        </div>

        {exportError && (
          <p
            role="alert"
            className="mt-3 text-xs text-red-600"
          >
            {exportError}
          </p>
        )}
      </header>

      {!filtered.length ? (
        <EmptyState
          title={
            jobs.length
              ? "No matching cost records"
              : "No completed workflow records"
          }
          description={
            jobs.length
              ? "Change the search or workflow filter."
              : "Recent completed analyses will appear here when usage data is available."
          }
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse text-sm">
            <thead className="border-y border-slate-200 bg-slate-50">
              <tr>
                <th
                  scope="col"
                  className="px-4 py-4 text-left text-xs font-bold text-slate-600"
                >
                  Job / Workflow
                </th>

                <SortHeader
                  label="Finished"
                  field="finished_at"
                />

                <SortHeader
                  label="Model calls"
                  field="llm_calls"
                />

                <SortHeader
                  label="Tokens"
                  field="tokens"
                />

                <SortHeader
                  label="Estimated cost"
                  field="estimated_cost_usd"
                />
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {filtered.map((job, index) => (
                <tr
                  key={`${job.job_id}-${index}`}
                  className="transition-colors hover:bg-orange-50/40"
                >
                  <td className="px-4 py-4">
                    <p className="text-xs font-extrabold capitalize">
                      {pretty(job.workflow)}
                    </p>

                    <p className="mt-2 max-w-[230px] break-all font-mono text-[10px] text-slate-500">
                      {job.job_id || "—"}
                    </p>
                  </td>

                  <td className="whitespace-nowrap px-4 py-4 text-xs text-slate-500">
                    {formatDate(job.finished_at)}
                  </td>

                  <td className="px-4 py-4 text-xs font-semibold tabular-nums">
                    {number(job.llm_calls)}
                  </td>

                  <td className="px-4 py-4 text-xs font-semibold tabular-nums">
                    {number(job.tokens)}
                  </td>

                  <td className="whitespace-nowrap px-4 py-4 text-sm font-black text-orange-600 tabular-nums">
                    {money(
                      job.estimated_cost_usd,
                      currency
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <footer className="border-t border-slate-100 bg-slate-50/50 px-5 py-4 text-[11px] leading-6 text-slate-500">
        The table contains the recent job sample
        returned by the backend, not the complete
        billing history. CSV exports include
        filtered records in their current sort
        order and retain USD as the source currency.
      </footer>
    </section>
  );
}

function EstimationNotice({ currency }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex items-start gap-3">
        <Info className="mt-0.5 h-5 w-5 shrink-0 text-orange-500" />

        <div className="min-w-0">
          <h3 className="text-sm font-extrabold">
            Understanding these estimates
          </h3>

          <div className="mt-3 space-y-2 text-xs leading-6 text-slate-500">
            <p>
              Cost figures are backend-generated
              estimates based on recorded model
              usage and configured model pricing.
              They do not represent actual provider
              invoices.
            </p>

            <p>
              Runtime totals, model breakdowns,
              agent costs and recent workflow
              records can represent different
              aggregation scopes. They should not
              be added together as independent
              expenditure.
            </p>

            <p>
              Historical agent and job estimates
              may use an assumed input/output
              token split rather than exact
              provider usage.
            </p>

            {USD_INR ? (
              <p>
                INR display conversion uses a
                configured rate of ₹
                {USD_INR.toFixed(2)} per USD.
                This is not a live exchange rate.
                Current display currency:{" "}
                {currency}.
              </p>
            ) : (
              <p>
                USD is the source currency.
                INR conversion is unavailable
                until a valid
                VITE_USD_INR_RATE value is
                configured.
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function CostSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading cost analytics"
      className="space-y-5"
    >
      <div className="lm-skeleton h-64 rounded-3xl" />

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {Array.from(
          { length: 4 },
          (_, index) => (
            <div
              key={index}
              className="lm-skeleton h-36"
            />
          )
        )}
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <div className="lm-skeleton h-72" />
        <div className="lm-skeleton h-72" />
      </div>
    </div>
  );
}

function CostWorkspace() {
  const [range, setRange] = useState(DEFAULT_TIME_RANGE);
  const [snapshot, setCosts] = useState(null);
  const costs = snapshot?.range === range ? snapshot.data : null;

  const [currency, setCurrency] =
    useState(USD_INR ? "INR" : "USD");

  const [loading, setLoading] =
    useState(true);

  const [error, setError] =
    useState("");

  const [lastRefresh, setLastRefresh] =
    useState(null);

  const mounted = useRef(false);
  const generation = useRef(0);
  const requestRef = useRef(null);

  const refresh = useCallback(async () => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const current = ++generation.current;
    const now = new Date();
    const bounds = timeRangeBounds(range, now);

    setLoading(true);
    setError("");
    setCosts(null);

    try {
      const response = await getObsCosts(range, now, controller.signal);

      if (
        !mounted.current ||
        current !== generation.current
      ) {
        return;
      }

      if (
        !response ||
        typeof response !== "object" ||
        Array.isArray(response)
      ) {
        throw new Error(
          "Unexpected cost analytics response."
        );
      }

      if (response.coverage !== "terminal_jobs_finished_in_window" || !sameTimeWindow(response, bounds)) {
        throw new Error("The backend did not return the requested historical cost window.");
      }
      if (!Array.isArray(response.recent_jobs) || response.recent_jobs.some(job => !inTimeWindow(job.finished_at, bounds))) {
        throw new Error("The backend returned cost records outside the requested window.");
      }
      setCosts({ range, data: response });
      setLastRefresh(new Date());
    } catch (err) {
      if (
        mounted.current &&
        current === generation.current
      ) {
        setError(
          typeof err?.message === "string"
            ? err.message
            : "Unable to retrieve cost analytics."
        );
      }
    } finally {
      if (current === generation.current) {
        requestRef.current = null;

        if (mounted.current) {
          setLoading(false);
        }
      }
    }
  }, [range]);

  useEffect(() => {
    mounted.current = true;

    refresh();

    return () => {
      mounted.current = false;
      generation.current += 1;
      requestRef.current?.abort();
      requestRef.current = null;
    };
  }, [refresh]);

  const analytics = useMemo(
    () => buildAnalytics(costs),
    [costs]
  );

  const tokensPerCall = ratio(
    costs?.total_tokens,
    costs?.total_llm_calls
  );

  const averageRecentCost = ratio(
    analytics.recentTotal,
    analytics.jobs.length
  );

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Resource intelligence
          </p>

          <h1 className="lm-page-title mt-2">
            Cost analytics
          </h1>

          <p className="lm-page-description">
            Understand AI expenditure,
            token consumption and workflow
            resource utilization.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <TimeRangeFilter value={range} onChange={setRange} />
          <div className="flex rounded-xl border border-slate-200 bg-white p-1">
            {[
              ["INR", IndianRupee],
              ["USD", DollarSign],
            ].map(([id, Icon]) => (
              <button
                key={id}
                type="button"
                disabled={
                  id === "INR" && !USD_INR
                }
                title={
                  id === "INR" && !USD_INR
                    ? "Configure VITE_USD_INR_RATE to enable INR"
                    : `Display costs in ${id}`
                }
                aria-pressed={currency === id}
                onClick={() => setCurrency(id)}
                className={`flex items-center gap-1.5 rounded-lg px-3 py-2.5 text-xs font-bold transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                  currency === id
                    ? "bg-black text-[#b8ff5d]"
                    : "text-slate-500 hover:text-black"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {id}
              </button>
            ))}
          </div>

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
      <p className="text-xs text-slate-600">Historical estimates cover recorded usage of terminal jobs finished in the selected UTC window, including failed or timed-out jobs when usage was persisted. In-flight and unrecorded calls are excluded. Model prices and token splits are estimated; the table is limited to the latest 10 recorded jobs.</p>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <Clock3 className="h-4 w-4" />

          Last retrieved:{" "}
          {formatDate(lastRefresh)}
          {costs && <span className="ml-2">{windowLabel({ start: costs.window_start, end: costs.window_end })}</span>}
        </div>

        {costs && (
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">
            {error ? (
              <AlertCircle className="h-4 w-4 text-amber-500" />
            ) : (
              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            )}

            {error
              ? "Previous snapshot"
              : "Backend snapshot"}
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />

          <div className="min-w-0 flex-1">
            <p className="break-words">
              {error}
            </p>

            {costs && (
              <p className="mt-2 text-xs">
                Displaying the last successfully
                retrieved snapshot.
              </p>
            )}
          </div>

          <button
            type="button"
            aria-label="Dismiss error"
            onClick={() => setError("")}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {loading && !costs ? (
        <CostSkeleton />
      ) : !costs ? (
        <section className="lm-card p-5">
          <EmptyState
            icon={Wallet}
            title="Cost analytics unavailable"
            description="Refresh the dashboard to retrieve the latest backend usage information."
          />

          <div className="flex justify-center pb-5">
            <button
              type="button"
              onClick={refresh}
              className="lm-btn-primary"
            >
              <RefreshCw className="h-4 w-4" />
              Retry
            </button>
          </div>
        </section>
      ) : (
        <div className="space-y-6 motion-safe:animate-page-in">
          {costs.recorded_jobs === 0 && <p role="status" className="lm-card p-4 text-sm">No recorded job usage in this time range.</p>}
          {costs.jobs_without_recorded_steps > 0 && <p className="text-xs text-slate-600">{costs.jobs_without_recorded_steps} terminal job(s) have no recorded steps; their cost is unknown.</p>}
          <CostHero
            costs={costs}
            currency={currency}
          />

          <section className="lm-stagger grid grid-cols-2 gap-4 xl:grid-cols-4">
            <MetricCard
              icon={Database}
              label="Input tokens"
              value={number(
                costs.prompt_tokens
              )}
              description="Model prompt consumption"
              color="#b8ff5d"
            />

            <MetricCard
              icon={Zap}
              label="Output tokens"
              value={number(
                costs.completion_tokens
              )}
              description="Generated model responses"
              color="#8b5cf6"
            />

            <MetricCard
              icon={Activity}
              label="Tokens per call"
              value={number(tokensPerCall)}
              description="Ratio of reported tokens to model calls"
              color="#0ea5e9"
            />

            <MetricCard
              icon={Calculator}
              label="Average recent job cost"
              value={money(
                averageRecentCost,
                currency
              )}
              description="Based on returned recent jobs"
              color="#10b981"
            />
          </section>

          <div className="grid items-start gap-5 xl:grid-cols-2">
            <TokenDistribution
              costs={costs}
            />

            <AgentCosts
              agents={analytics.agents}
              total={analytics.agentTotal}
              currency={currency}
            />
          </div>

          <div className="grid items-start gap-5 xl:grid-cols-2">
            <ModelCosts
              models={analytics.models}
              currency={currency}
            />

            <WorkflowCosts
              workflows={
                analytics.workflowCosts
              }
              currency={currency}
            />
          </div>

          <RecentJobs
            jobs={analytics.jobs}
            currency={currency}
          />

          <EstimationNotice
            currency={currency}
          />
        </div>
      )}
    </div>
  );
}

export default function CostAnalysisPage() {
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
          icon={LockKeyhole}
          title="Administrator access required"
          description="Cost analytics is restricted to authorized administrators."
        />
      </section>
    );
  }

  return (
    <CostWorkspace
      key={
        user.user_id ||
        user.id ||
        user.email ||
        "admin"
      }
    />
  );
}
