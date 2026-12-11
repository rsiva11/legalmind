
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock3,
  FileDown,
  FileText,
  Fingerprint,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

import {
  downloadReportPdf,
  downloadReportMarkdown,
} from "../api/analysis";

import OrchestrationPipeline from "./OrchestrationPipeline";

const TABS = [
  ["overview", "Overview"],
  ["risks", "Risk findings"],
  ["compliance", "Compliance"],
  ["evidence", "Verification"],
  ["recommendations", "Recommendations"],
];

function humanize(value) {
  return String(value ?? "Unknown")
    .replaceAll("_", " ");
}

function Evidence({ items = [] }) {
  if (!items.length) return null;

  return (
    <details className="mt-4 rounded-xl border border-orange-100 bg-orange-50/50 p-3">
      <summary className="cursor-pointer text-xs font-bold text-orange-800">
        Supporting evidence ({items.length})
      </summary>

      <div className="mt-3 space-y-3">
        {items.map((item, index) => (
          <div
            key={index}
            className="border-l-2 border-orange-400 pl-3"
          >
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">
              {item.quote}
            </p>

            <p className="mt-2 text-[11px] font-semibold text-slate-500">
              {item.label || "Evidence reference"}
              {item.page_number != null
                ? ` · Page ${item.page_number}`
                : ""}
            </p>
          </div>
        ))}
      </div>
    </details>
  );
}

function FindingCard({
  title,
  status,
  description,
  evidence,
  severity,
}) {
  const negative = [
    "non_compliant",
    "critical",
    "high",
    "triggered",
  ].includes(status);

  const positive = [
    "compliant",
    "not_triggered",
    "low",
  ].includes(status);

  const style = negative
    ? "bg-red-50 text-red-700"
    : positive
      ? "bg-emerald-50 text-emerald-700"
      : "bg-amber-50 text-amber-800";

  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-5 transition-shadow hover:shadow-md">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="text-sm font-bold text-zinc-950">
          {title}
        </h3>

        <span
          className={`rounded-full px-3 py-1 text-[11px] font-bold capitalize ${style}`}
        >
          {humanize(status)}
        </span>
      </div>

      {severity && (
        <p className="mt-2 text-xs font-semibold capitalize text-slate-500">
          Severity: {humanize(severity)}
        </p>
      )}

      <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-slate-600">
        {description ||
          "No additional explanation available."}
      </p>

      <Evidence items={evidence || []} />
    </article>
  );
}

function EmptyState({ message }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-200 bg-slate-50 p-8 text-center text-sm text-slate-500">
      {message}
    </div>
  );
}

function Metric({ label, value }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="break-words text-xl font-black capitalize tabular-nums">
        {value ?? "—"}
      </div>

      <p className="mt-1 text-xs text-slate-500">
        {label}
      </p>
    </div>
  );
}

function StatusPanel({
  result,
  error,
  onRefresh,
  isAdmin,
}) {
  const status = result?.status;

  if (error) {
    return (
      <div
        role="alert"
        className="rounded-2xl border border-red-200 bg-red-50 p-5"
      >
        <h3 className="flex items-center gap-2 font-bold text-red-800">
          <AlertCircle className="h-5 w-5" />
          Unable to retrieve analysis
        </h3>

        <p className="mt-2 text-sm text-red-700">
          {error}
        </p>

        <button
          type="button"
          onClick={onRefresh}
          className="lm-btn-secondary mt-4"
        >
          <RefreshCw className="h-4 w-4" />
          Retry
        </button>
      </div>
    );
  }

  if (!result || status === "running") {
    return (
      <div
        role="status"
        className="rounded-2xl border border-orange-200 bg-orange-50 p-6"
      >
        <div className="flex items-start gap-4">
          <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-[#ff7300] text-black">
            <Loader2 className="h-6 w-6 animate-spin" />
          </div>

          <div>
            <h3 className="font-bold text-orange-950">
              {result
                ? "Multi-agent analysis in progress"
                : "Retrieving analysis status"}
            </h3>

            <p className="mt-2 text-sm leading-relaxed text-orange-900/80">
              The server is processing your request.
              This page will update automatically
              when a new result becomes available.
            </p>
          </div>
        </div>

        <div
          role="progressbar"
          aria-label="Waiting for analysis"
          className="mt-5 h-2 overflow-hidden rounded-full bg-orange-200"
        >
          <div className="h-full w-full animate-pulse rounded-full bg-[#ff7300]" />
        </div>
      </div>
    );
  }

  if (status === "pending_review") {
    return (
      <div
        role="status"
        className="rounded-2xl border border-amber-200 bg-amber-50 p-6"
      >
        <h3 className="flex items-center gap-2 font-bold text-amber-900">
          <Clock3 className="h-5 w-5" />
          Awaiting human review
        </h3>

        <p className="mt-3 text-sm leading-7 text-amber-800">
          {result.notice ||
            "This analysis requires administrator review before its findings can be released."}
        </p>

        <p className="mt-2 text-xs text-amber-700">
          Report content and downloads remain
          unavailable until the server authorizes release.
        </p>

        <div className="mt-5 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={onRefresh}
            className="lm-btn-secondary"
          >
            <RefreshCw className="h-4 w-4" />
            Check review status
          </button>

          {isAdmin && (
            <Link
              to="/review"
              className="lm-btn-primary"
            >
              Open review queue
              <ArrowRight className="h-4 w-4" />
            </Link>
          )}
        </div>
      </div>
    );
  }

  return (
    <div
      role="status"
      className="rounded-2xl border border-red-200 bg-red-50 p-6"
    >
      <h3 className="flex items-center gap-2 font-bold capitalize text-red-800">
        <ShieldAlert className="h-5 w-5" />
        {humanize(status)}
      </h3>

      <p className="mt-2 text-sm leading-relaxed text-red-700">
        {result.notice ||
          "This analysis is not available for release."}
      </p>

      {result.reviewer_note && (
        <p className="mt-3 whitespace-pre-wrap text-sm text-red-800">
          Review note: {result.reviewer_note}
        </p>
      )}
    </div>
  );
}

export default function ContractAnalysisReport({
  jobId,
  result,
  risks,
  compliance,
  error,
  detailError,
  onRefresh,
  isAdmin,
}) {
  const [tab, setTab] = useState("overview");
  const [downloading, setDownloading] =
    useState(false);

  const [downloadError, setDownloadError] =
    useState("");

  const released =
    result?.status === "released" && !error;

  const orchestration = result?.orchestration;
  const verification = orchestration?.verification;

  async function handleDownload(format) {
    if (!released || downloading) return;

    setDownloading(true);
    setDownloadError("");

    try {
      if (format === "pdf") {
        await downloadReportPdf(jobId);
      } else {
        await downloadReportMarkdown(jobId);
      }
    } catch (err) {
      setDownloadError(
        err.message || "Report download failed."
      );
    } finally {
      setDownloading(false);
    }
  }

  return (
    <section className="space-y-5 animate-page-in">
      <div className="lm-card overflow-hidden">
        <header className="border-b border-slate-100 p-5 sm:p-7">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <p className="lm-eyebrow">
                Analysis workspace
              </p>

              <h2 className="mt-2 text-2xl font-black tracking-tight">
                Contract intelligence report
              </h2>

              <p className="mt-2 break-all font-mono text-[11px] text-slate-500">
                Job ID: {jobId}
              </p>
            </div>

            {released && (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={downloading}
                  onClick={() =>
                    handleDownload("markdown")
                  }
                  className="lm-btn-secondary"
                >
                  <FileText className="h-4 w-4" />
                  Markdown
                </button>

                <button
                  type="button"
                  disabled={downloading}
                  onClick={() =>
                    handleDownload("pdf")
                  }
                  className="lm-btn-primary"
                >
                  {downloading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <FileDown className="h-4 w-4" />
                  )}

                  Download PDF
                </button>
              </div>
            )}
          </div>
        </header>

        <div className="space-y-5 p-5 sm:p-7">
          {!released ? (
            <StatusPanel
              result={result}
              error={error}
              onRefresh={onRefresh}
              isAdmin={isAdmin}
            />
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="lm-status-success">
                  <CheckCircle2 className="h-4 w-4" />
                  Report released
                </span>

                {result.reviewed && (
                  <span className="inline-flex items-center gap-2 rounded-full bg-violet-50 px-3 py-1.5 text-xs font-bold text-violet-700">
                    <ShieldCheck className="h-4 w-4" />
                    Human reviewed
                  </span>
                )}
              </div>

              {result.notice && (
                <p className="rounded-xl bg-slate-50 p-4 text-sm text-slate-600">
                  {result.notice}
                </p>
              )}

              {result.reviewer_note && (
                <div className="rounded-xl border border-violet-100 bg-violet-50 p-4">
                  <h3 className="text-xs font-bold text-violet-800">
                    Reviewer note
                  </h3>

                  <p className="mt-2 whitespace-pre-wrap text-sm text-violet-900">
                    {result.reviewer_note}
                  </p>
                </div>
              )}

              {downloadError && (
                <p
                  role="alert"
                  className="rounded-xl bg-red-50 p-3 text-sm text-red-700"
                >
                  {downloadError}
                </p>
              )}

              {detailError && (
                <div
                  role="alert"
                  className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"
                >
                  {detailError}

                  <button
                    type="button"
                    onClick={onRefresh}
                    className="ml-3 font-bold underline"
                  >
                    Retry
                  </button>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <Metric
                  label="Risk level"
                  value={
                    risks?.score?.level
                      ? humanize(risks.score.level)
                      : null
                  }
                />

                <Metric
                  label="Risk points"
                  value={risks?.score?.total_points}
                />

                <Metric
                  label="Verification result"
                  value={
                    verification?.result
                      ? humanize(verification.result)
                      : null
                  }
                />

                <Metric
                  label="Withheld findings"
                  value={verification?.withheld_count}
                />
              </div>

              <nav
                aria-label="Report sections"
                className="flex gap-2 overflow-x-auto border-b border-slate-200 pb-3"
              >
                {TABS.map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={tab === id}
                    onClick={() => setTab(id)}
                    className={`shrink-0 rounded-xl px-4 py-2.5 text-xs font-bold transition-all ${
                      tab === id
                        ? "bg-black text-[#ff7300]"
                        : "bg-slate-50 text-slate-600 hover:bg-orange-50"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </nav>

              <div
                key={tab}
                className="space-y-4 animate-page-in"
              >
                {tab === "overview" && (
                  <>
                    <h3 className="text-lg font-extrabold">
                      Executive summary
                    </h3>

                    <p className="whitespace-pre-wrap break-words rounded-2xl bg-slate-50 p-5 text-sm leading-8 text-slate-700">
                      {result.summary?.overview ||
                        "No summary available."}
                    </p>

                    <h3 className="pt-3 font-bold">
                      Key contract facts
                    </h3>

                    {result.summary?.key_facts?.length ? (
                      result.summary.key_facts.map(
                        (fact, index) => (
                          <div
                            key={index}
                            className="flex items-start gap-3 rounded-xl border border-slate-100 p-4"
                          >
                            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />

                            <p className="break-words text-sm leading-relaxed text-slate-700">
                              {typeof fact === "string"
                                ? fact
                                : fact?.text}
                            </p>
                          </div>
                        )
                      )
                    ) : (
                      <EmptyState message="No released contract facts available." />
                    )}
                  </>
                )}

                {tab === "risks" && (
                  <>
                    <h3 className="flex items-center gap-2 text-lg font-extrabold">
                      <ShieldAlert className="h-5 w-5 text-red-600" />
                      Contract risk assessment
                    </h3>

                    {!risks ? (
                      <EmptyState message="Risk report unavailable." />
                    ) : (
                      <>
                        {!risks.findings?.length &&
                          !risks.candidates?.length && (
                            <EmptyState message="No released risk findings." />
                          )}

                        {risks.findings?.map(
                          (finding, index) => (
                            <FindingCard
                              key={index}
                              title={finding.rule_name}
                              status={finding.outcome}
                              severity={finding.severity}
                              description={
                                finding.explanation ||
                                finding.detail
                              }
                              evidence={finding.evidence}
                            />
                          )
                        )}

                        {risks.candidates?.map(
                          (candidate, index) => (
                            <FindingCard
                              key={`candidate-${index}`}
                              title={candidate.title}
                              status="suggested_for_review"
                              severity={candidate.category}
                              description={candidate.description}
                              evidence={candidate.evidence}
                            />
                          )
                        )}
                      </>
                    )}
                  </>
                )}

                {tab === "compliance" && (
                  <>
                    <h3 className="flex items-center gap-2 text-lg font-extrabold">
                      <ShieldCheck className="h-5 w-5 text-emerald-600" />
                      Compliance assessment
                    </h3>

                    {compliance?.findings?.length ? (
                      compliance.findings.map(
                        (finding, index) => (
                          <FindingCard
                            key={index}
                            title={finding.rule_name}
                            status={finding.status}
                            description={
                              finding.explanation ||
                              finding.detail
                            }
                            evidence={finding.evidence}
                          />
                        )
                      )
                    ) : (
                      <EmptyState message="No released compliance findings available." />
                    )}
                  </>
                )}

                {tab === "evidence" && (
                  <>
                    <h3 className="flex items-center gap-2 text-lg font-extrabold">
                      <Fingerprint className="h-5 w-5 text-violet-600" />
                      Evidence verification
                    </h3>

                    {verification ? (
                      <div className="space-y-4">
                        <div className="grid gap-3 sm:grid-cols-3">
                          <Metric
                            label="Result"
                            value={humanize(
                              verification.result
                            )}
                          />

                          <Metric
                            label="Semantic verification"
                            value={
                              verification.semantic_checked
                                ? "Performed"
                                : "Not performed"
                            }
                          />

                          <Metric
                            label="Withheld"
                            value={
                              verification.withheld_count
                            }
                          />
                        </div>

                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                          {Object.entries(
                            verification.counts || {}
                          ).map(([name, value]) => (
                            <Metric
                              key={name}
                              label={humanize(name)}
                              value={value}
                            />
                          ))}
                        </div>

                        {verification.issue_codes?.length > 0 && (
                          <div className="rounded-xl bg-amber-50 p-4">
                            <h4 className="text-sm font-bold text-amber-900">
                              Verification issues
                            </h4>

                            <ul className="mt-2 space-y-1 text-xs text-amber-800">
                              {verification.issue_codes.map(
                                (code, index) => (
                                  <li key={index}>
                                    {humanize(code)}
                                  </li>
                                )
                              )}
                            </ul>
                          </div>
                        )}
                      </div>
                    ) : (
                      <EmptyState message="Verification metadata unavailable." />
                    )}

                    <h3 className="pt-3 font-bold">
                      Statutory references
                    </h3>

                    {orchestration?.legal_references?.length ? (
                      orchestration.legal_references.map(
                        (reference, index) => (
                          <div
                            key={index}
                            className="flex items-start gap-3 rounded-xl border border-slate-200 p-4"
                          >
                            <BookOpen className="h-5 w-5 shrink-0 text-orange-600" />

                            <div>
                              <p className="text-sm font-bold">
                                {reference.source_title}
                              </p>

                              <p className="mt-1 text-xs text-slate-500">
                                {reference.page_number != null
                                  ? `Page ${reference.page_number}`
                                  : "Legal knowledge reference"}
                              </p>
                            </div>
                          </div>
                        )
                      )
                    ) : (
                      <EmptyState message="No statutory references returned." />
                    )}
                  </>
                )}

                {tab === "recommendations" && (
                  <>
                    <h3 className="text-lg font-extrabold">
                      Recommended next steps
                    </h3>

                    {result.recommendations?.length ? (
                      result.recommendations.map(
                        (recommendation, index) => (
                          <div
                            key={index}
                            className="flex items-start gap-4 rounded-2xl border border-orange-100 bg-orange-50/40 p-4"
                          >
                            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[#ff7300] text-xs font-black text-black">
                              {index + 1}
                            </span>

                            <p className="text-sm leading-7 text-slate-700">
                              {recommendation.text}
                            </p>
                          </div>
                        )
                      )
                    ) : (
                      <EmptyState message="No recommendations returned." />
                    )}
                  </>
                )}
              </div>

              {result.warnings?.length > 0 && (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-5">
                  <h3 className="flex items-center gap-2 text-sm font-bold text-amber-900">
                    <AlertCircle className="h-4 w-4" />
                    Analysis limitations
                  </h3>

                  <ul className="mt-3 list-disc space-y-2 pl-5 text-xs leading-relaxed text-amber-800">
                    {result.warnings.map(
                      (warning, index) => (
                        <li key={index}>
                          {warning}
                        </li>
                      )
                    )}
                  </ul>
                </div>
              )}

              <p className="border-t border-slate-100 pt-5 text-xs leading-relaxed text-slate-500">
                AI-assisted legal analysis is not a
                substitute for qualified legal advice.
                Review findings against the original
                contract and applicable law.
              </p>
            </>
          )}
        </div>
      </div>

      {released && orchestration && (
        <OrchestrationPipeline
          orchestration={orchestration}
        />
      )}
    </section>
  );
}
