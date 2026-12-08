import {
  BookOpen,
  CheckCircle2,
  Clock,
  Cpu,
  DollarSign,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";

const LABELS = {
  contract: "Contract Agent",
  research: "Research Agent",
  compliance: "Compliance Agent",
  risk: "Risk Agent",
  verification: "Verification Gate",
  summary: "Summary Agent",
  legal_assistant: "Legal Assistant",
  document_qa: "Document QA",
};

export default function OrchestrationPipeline({ orchestration }) {
  if (!orchestration) return null;

  const {
    duration_ms = 0,
    total_llm_calls = 0,
    total_tokens = 0,
    estimated_cost_usd = 0,
    steps = [],
    verification,
    legal_references = [],
    guardrail_blocks = 0,
    guardrail_flags = 0,
  } = orchestration;

  return (
    <div className="rounded-2xl bg-gradient-to-br from-[#101B35] via-[#1B2B57] to-[#2B3275] text-white p-5 sm:p-6 space-y-5 shadow-md animate-page-in">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-white/10 grid place-items-center">
            <Cpu className="w-5 h-5 text-[#27C5E8]" />
          </div>
          <div>
            <h3 className="font-display text-sm font-bold">Multi-Agent Orchestration Trace</h3>
            <p className="text-[11px] text-indigo-200">
              Live execution across specialized agents, guardrails, and verification
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-white/10">
            <Clock className="w-3.5 h-3.5 text-[#27C5E8]" />
            {(duration_ms / 1000).toFixed(1)}s
          </span>
          <span className="px-2.5 py-1 rounded-full bg-white/10">
            {total_llm_calls} LLM calls · {total_tokens.toLocaleString()} tokens
          </span>
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#18B89A]/20 text-[#27C5E8] font-semibold">
            <DollarSign className="w-3.5 h-3.5" />
            {Number(estimated_cost_usd).toFixed(5)}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
        {steps.map((step, i) => {
          const ok = step.status === "ok";
          return (
            <div
              key={`${step.agent}-${i}`}
              className={`rounded-xl p-3 border transition-all ${
                ok ? "bg-white/5 border-white/10 hover:border-[#27C5E8]/50" : "bg-rose-500/15 border-rose-400/40"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-200">
                  Step {i + 1}
                </span>
                {ok ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#18B89A]" />
                ) : (
                  <XCircle className="w-3.5 h-3.5 text-[#F47777]" />
                )}
              </div>
              <div className="text-xs font-bold mt-1 truncate">{LABELS[step.agent] || step.agent}</div>
              <div className="text-[11px] text-indigo-200 mt-1">
                {step.duration_ms} ms · {step.tokens} tok
              </div>
              {step.error_type && <div className="text-[10px] text-rose-300 mt-0.5 truncate">{step.error_type}</div>}
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-white/10 text-xs">
        <div className="flex flex-wrap items-center gap-4">
          {verification && (
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-[#18B89A]" />
              Verification: <strong className="uppercase">{verification.result.replaceAll("_", " ")}</strong>
              {verification.withheld_count > 0 && (
                <span className="text-[#F5B942]">({verification.withheld_count} withheld)</span>
              )}
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 text-indigo-100">
            <ShieldAlert className="w-4 h-4 text-[#F5B942]" />
            Guardrails: {guardrail_blocks} blocked, {guardrail_flags} flagged
          </span>
        </div>

        {legal_references.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <BookOpen className="w-3.5 h-3.5 text-[#27C5E8]" />
            <span className="text-indigo-200">Statutory refs:</span>
            {legal_references.slice(0, 3).map((ref, idx) => (
              <span key={idx} className="px-2 py-0.5 rounded-lg bg-white/10 text-[11px]">
                {ref.source_title}
                {ref.page_number ? ` p.${ref.page_number}` : ""}
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}