import { useEffect, useRef, useState } from "react";

import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  CheckCircle2,
  ChevronRight,
  Clock3,
  FileText,
  History,
  Inbox,
  Loader2,
  LockKeyhole,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";

import {
  decideReview,
  escalateOverdueReviews,
  escalateReview,
  getOverdueReviews,
  getReviewDetail,
  getReviewQueue,
} from "../api/governance";

import { useAuth } from "../context/AuthContext";

const DECISIONS = {
  approve: {
    title: "Approve analysis",
    description:
      "Authorize release of the verified analysis.",
  },
  modify: {
    title: "Modify overview and approve",
    description:
      "Replace the executive overview before authorizing release.",
  },
  reject: {
    title: "Reject analysis",
    description:
      "Prevent this analysis from being released.",
  },
};

const array = (value) =>
  Array.isArray(value) ? value : [];

const pretty = (value) =>
  String(value ?? "Unknown").replaceAll("_", " ");

function formatDate(value) {
  if (!value) return "—";

  const date = new Date(value);

  return Number.isNaN(date.getTime())
    ? "—"
    : date.toLocaleString();
}

function readable(value) {
  if (value == null) return "—";

  if (typeof value === "object") {
    return JSON.stringify(value, null, 2);
  }

  return String(value);
}

function Status({ value }) {
  const colors = {
    pending: "bg-amber-100 text-amber-800",
    high: "bg-red-100 text-red-700",
    normal: "bg-slate-100 text-slate-700",
    approved: "bg-emerald-100 text-emerald-700",
    modified: "bg-blue-100 text-blue-700",
    rejected: "bg-red-100 text-red-700",
  };

  return (
    <span
      className={`inline-flex rounded-full px-3 py-1 text-xs font-bold capitalize ${
        colors[value] || colors.normal
      }`}
    >
      {pretty(value)}
    </span>
  );
}

function Loading({ message = "Loading..." }) {
  return (
    <div
      role="status"
      className="flex min-h-[240px] flex-col items-center justify-center gap-3"
    >
      <Loader2 className="h-7 w-7 animate-spin text-orange-500" />

      <p className="text-sm text-slate-500">
        {message}
      </p>
    </div>
  );
}

function Message({ error, children }) {
  const Icon = error ? AlertCircle : CheckCircle2;

  return (
    <div
      role={error ? "alert" : "status"}
      className={`flex items-start gap-3 rounded-xl border p-4 text-sm ${
        error
          ? "border-red-200 bg-red-50 text-red-800"
          : "border-emerald-200 bg-emerald-50 text-emerald-800"
      }`}
    >
      <Icon className="mt-0.5 h-5 w-5 shrink-0" />

      <div className="min-w-0 break-words">
        {children}
      </div>
    </div>
  );
}

function Metric({ label, value, icon: Icon }) {
  return (
    <article className="lm-card flex items-center gap-4 p-5">
      <div className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-600">
        <Icon className="h-6 w-6" />
      </div>

      <div>
        <p className="text-3xl font-black tabular-nums">
          {value ?? "—"}
        </p>

        <p className="mt-1 text-sm text-slate-500">
          {label}
        </p>
      </div>
    </article>
  );
}

function Section({ number, title, description, children }) {
  return (
    <section className="lm-card overflow-hidden">
      <header className="flex items-start gap-4 border-b border-slate-100 p-5 sm:p-6">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-orange-100 font-bold text-orange-700">
          {number}
        </span>

        <div>
          <h2 className="text-lg font-bold text-zinc-950">
            {title}
          </h2>

          <p className="mt-1 text-sm leading-6 text-slate-500">
            {description}
          </p>
        </div>
      </header>

      <div className="space-y-5 p-5 sm:p-6">
        {children}
      </div>
    </section>
  );
}

function ReviewReasons({ review }) {
  const reasons = array(review.reasons);
  const codes = array(review.codes);

  return (
    <Section
      number="1"
      title="Why does this analysis need review?"
      description="The system has flagged this result for administrator inspection."
    >
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-1 h-5 w-5 shrink-0 text-amber-700" />

          <div>
            <h3 className="font-bold text-amber-900">
              {review.status === "pending"
                ? "Release is on hold"
                : "Human review was required"}
            </h3>

            <p className="mt-1 text-sm leading-6 text-amber-800">
              {review.status === "pending"
                ? "The user cannot receive the held analysis until an authorized release decision is recorded."
                : "A review decision has already been recorded for this analysis."}
            </p>
          </div>
        </div>
      </div>

      {reasons.length ? (
        <ul className="space-y-3">
          {reasons.map((reason, index) => (
            <li
              key={index}
              className="flex gap-3 rounded-xl border border-slate-200 p-4 text-sm leading-6"
            >
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-orange-500" />

              <span className="break-words">
                {readable(reason)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-slate-500">
          No explanatory review reasons were returned.
        </p>
      )}

      {codes.length > 0 && (
        <details className="rounded-xl border border-slate-200 p-4">
          <summary className="cursor-pointer text-sm font-semibold">
            Technical review codes
          </summary>

          <div className="mt-3 flex flex-wrap gap-2">
            {codes.map((code, index) => (
              <span
                key={index}
                className="break-all rounded-lg bg-slate-100 px-3 py-2 font-mono text-xs"
              >
                {readable(code)}
              </span>
            ))}
          </div>
        </details>
      )}
    </Section>
  );
}

function Citations({ values }) {
  const citations = array(values);

  if (!citations.length) return null;

  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {citations.map((citation, index) => (
        <span
          key={index}
          className="whitespace-pre-wrap break-all rounded-lg bg-orange-50 px-3 py-1.5 text-xs font-medium text-orange-800"
        >
          {readable(citation)}
        </span>
      ))}
    </div>
  );
}

function Findings({ detail }) {
  const brief = detail.brief || {};
  const state = detail.job?.result;

  const structuredFacts = array(
    state?.summary?.key_facts
  );

  const facts = structuredFacts.length
    ? structuredFacts
    : array(brief.key_facts);

  const risks = array(state?.risk?.findings);
  const compliance = array(
    state?.compliance?.findings
  );

  const counts = Object.entries(
    brief.compliance_counts || {}
  );

  return (
    <Section
      number="2"
      title="Understand the analysis"
      description="Inspect the proposed findings before making a release decision."
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Risk assessment
          </p>

          <p className="mt-2 text-2xl font-black capitalize">
            {brief.risk_level
              ? pretty(brief.risk_level)
              : "Not available"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Risk points
          </p>

          <p className="mt-2 text-2xl font-black">
            {brief.risk_points ?? "—"}
          </p>
        </div>
      </div>

      {brief.overview && (
        <article>
          <h3 className="mb-3 font-bold">
            Executive overview
          </h3>

          <p className="whitespace-pre-wrap break-words rounded-xl bg-slate-50 p-5 text-sm leading-7">
            {brief.overview}
          </p>
        </article>
      )}

      {facts.length > 0 && (
        <article>
          <h3 className="mb-3 font-bold">
            Key contract facts
          </h3>

          <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
            {facts.map((fact, index) => (
              <div
                key={index}
                className="flex items-start gap-3 p-4"
              >
                <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-orange-50 text-xs font-bold text-orange-700">
                  {index + 1}
                </span>

                <div className="min-w-0 flex-1">
                  <p className="whitespace-pre-wrap break-words text-sm leading-7">
                    {typeof fact === "string"
                      ? fact
                      : readable(fact?.text)}
                  </p>

                  <Citations
                    values={fact?.citations}
                  />
                </div>
              </div>
            ))}
          </div>
        </article>
      )}

      {risks.length > 0 && (
        <article>
          <h3 className="mb-3 font-bold">
            Risk findings
          </h3>

          <div className="space-y-3">
            {risks.map((risk, index) => (
              <div
                key={index}
                className="rounded-xl border border-slate-200 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="font-semibold">
                    {risk.rule_name ||
                      `Risk finding ${index + 1}`}
                  </h4>

                  <Status value={risk.severity} />
                </div>

                <p className="mt-2 text-xs font-semibold capitalize text-slate-500">
                  Outcome: {pretty(risk.outcome)}
                </p>

                <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6">
                  {readable(risk.detail)}
                </p>

                {risk.explanation && (
                  <p className="mt-2 text-sm leading-6 text-slate-600">
                    {readable(risk.explanation)}
                  </p>
                )}
              </div>
            ))}
          </div>
        </article>
      )}

      {counts.length > 0 && (
        <article>
          <h3 className="mb-3 font-bold">
            Compliance assessment
          </h3>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {counts.map(([name, value]) => (
              <div
                key={name}
                className="rounded-xl border border-slate-200 p-4"
              >
                <p className="text-2xl font-black">
                  {readable(value)}
                </p>

                <p className="mt-1 text-sm capitalize text-slate-500">
                  {pretty(name)}
                </p>
              </div>
            ))}
          </div>
        </article>
      )}

      {compliance.length > 0 && (
        <article className="space-y-3">
          {compliance.map((finding, index) => (
            <div
              key={index}
              className="rounded-xl border border-slate-200 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-semibold">
                  {finding.rule_name ||
                    `Compliance finding ${index + 1}`}
                </h4>

                <Status value={finding.status} />
              </div>

              <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6">
                {readable(finding.detail)}
              </p>

              {finding.explanation && (
                <p className="mt-2 text-sm leading-6 text-slate-600">
                  {readable(finding.explanation)}
                </p>
              )}
            </div>
          ))}
        </article>
      )}

      {brief.model_answer && (
        <article>
          <h3 className="mb-3 font-bold">
            Proposed AI response
          </h3>

          <p className="whitespace-pre-wrap break-words rounded-xl bg-slate-50 p-5 text-sm leading-7">
            {brief.model_answer}
          </p>
        </article>
      )}

      {!brief.overview &&
        !brief.model_answer &&
        !facts.length &&
        !risks.length &&
        !compliance.length && (
          <p className="text-sm text-slate-500">
            No readable analysis findings were returned.
          </p>
        )}
    </Section>
  );
}

function EvidenceRecord({ title, data }) {
  if (data == null) return null;

  return (
    <details className="rounded-xl border border-slate-200">
      <summary className="cursor-pointer p-4 text-sm font-semibold">
        {title}
      </summary>

      <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-50 p-4 font-mono text-xs leading-6">
        {JSON.stringify(data, null, 2)}
      </pre>
    </details>
  );
}

function EvidenceInspection({ detail }) {
  const state = detail.job?.result;
  const verification = state?.verification;

  const withheld = array(
    detail.brief?.withheld_items
  );

  return (
    <Section
      number="3"
      title="Inspect evidence and verification"
      description="Check supporting records and identify findings that were withheld."
    >
      {!state ? (
        <Message error>
          The underlying analysis record is unavailable.
          Approval should not proceed.
        </Message>
      ) : (
        <>
          {verification ? (
            <div className="rounded-xl border border-slate-200 p-5">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-orange-600" />

                <h3 className="font-bold">
                  Verification result
                </h3>
              </div>

              <p className="mt-3 text-sm capitalize">
                Result: {pretty(verification.result)}
              </p>

              <p className="mt-2 text-sm text-slate-600">
                Semantic verification:{" "}
                {verification.semantic_checked === true
                  ? "Performed"
                  : verification.semantic_checked === false
                    ? "Not performed"
                    : "Not reported"}
              </p>
            </div>
          ) : (
            <p className="rounded-xl bg-slate-50 p-4 text-sm text-slate-600">
              No verification record was returned.
            </p>
          )}

          <div className="rounded-xl border border-amber-200 bg-amber-50 p-5">
            <h3 className="font-bold text-amber-900">
              Withheld findings ({withheld.length})
            </h3>

            <p className="mt-2 text-sm leading-6 text-amber-800">
              Withheld items must not be treated as
              confirmed contractual findings.
            </p>

            {withheld.length > 0 ? (
              <ul className="mt-3 space-y-2">
                {withheld.map((item, index) => (
                  <li
                    key={index}
                    className="break-all rounded-lg bg-white/70 p-3 font-mono text-xs text-amber-900"
                  >
                    {readable(item)}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-3 text-sm text-amber-800">
                No withheld item IDs were reported.
              </p>
            )}
          </div>

          <EvidenceRecord
            title="Contract extraction and supporting evidence"
            data={state.contract}
          />

          <EvidenceRecord
            title="Legal research and statutory references"
            data={state.research}
          />

          <EvidenceRecord
            title="Risk assessment record"
            data={state.risk}
          />

          <EvidenceRecord
            title="Compliance assessment record"
            data={state.compliance}
          />

          <EvidenceRecord
            title="Detailed verification record"
            data={verification}
          />

          <EvidenceRecord
            title="Complete server analysis record — advanced"
            data={state}
          />
        </>
      )}
    </Section>
  );
}

function DecisionPanel({
  detail,
  accountId,
  busy,
  onDecision,
  onEscalate,
}) {
  const [decision, setDecision] = useState("");
  const [note, setNote] = useState("");
  const [replacement, setReplacement] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  const review = detail.review;
  const job = detail.job;
  const state = job?.result;

  const owner =
    job?.initiator_id || state?.initiator_id;

  const ownerConflict = Boolean(
    job?.initiator_id &&
      state?.initiator_id &&
      job.initiator_id !== state.initiator_id
  );

  const selfReview = Boolean(
    accountId && owner && accountId === owner
  );

  const identityValid = Boolean(
    job &&
      state &&
      review.review_id === job.job_id &&
      review.job_id === job.job_id &&
      review.workflow === job.workflow &&
      (review.document_id ?? null) ===
        (job.document_id ?? null)
  );

  const eligible = Boolean(
    identityValid &&
      accountId &&
      owner &&
      !ownerConflict &&
      job.status === "completed" &&
      state.status === "completed" &&
      state.needs_human_review === true
  );

  const allowed = array(
    detail.allowed_decisions
  ).filter((item) =>
    Object.prototype.hasOwnProperty.call(
      DECISIONS,
      item
    )
  );

  function permitted(value) {
    return (
      eligible &&
      review.status === "pending" &&
      allowed.includes(value) &&
      !(
        selfReview &&
        ["approve", "modify"].includes(value)
      )
    );
  }

  const valid =
    permitted(decision) &&
    confirmed &&
    (decision !== "reject" ||
      note.trim().length >= 10) &&
    (decision !== "modify" ||
      replacement.trim().length >= 20);

  async function submit(event) {
    event.preventDefault();

    if (!valid || busy) return;

    await onDecision({
      decision,
      note: note.trim() || null,
      replacement_text:
        decision === "modify"
          ? replacement.trim()
          : null,
    });
  }

  return (
    <Section
      number="4"
      title="Record your decision"
      description="Choose whether the analysis may be released. Your decision is recorded in the review history."
    >
      {review.status !== "pending" ? (
        <div className="space-y-3">
          <Status value={review.status} />

          <p className="text-sm text-slate-600">
            Decision recorded:{" "}
            {formatDate(review.decided_at)}
          </p>

          {review.note && (
            <p className="whitespace-pre-wrap break-words rounded-xl bg-slate-50 p-4 text-sm leading-6">
              {review.note}
            </p>
          )}
        </div>
      ) : (
        <form
          onSubmit={submit}
          className="space-y-5"
        >
          {!eligible && (
            <Message error>
              This analysis is not currently eligible
              for a release decision. Its identity,
              ownership or completion status could
              not be validated.
            </Message>
          )}

          {selfReview && (
            <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
              <LockKeyhole className="h-5 w-5 shrink-0" />

              <p>
                You initiated this analysis. Another
                administrator must approve or modify it.
              </p>
            </div>
          )}

          <fieldset
            disabled={busy}
            className="space-y-3"
          >
            <legend className="mb-3 font-bold">
              Select a decision
            </legend>

            {Object.entries(DECISIONS).map(
              ([value, config]) => {
                const enabled = permitted(value);

                return (
                  <label
                    key={value}
                    className={`flex items-start gap-3 rounded-xl border p-4 transition-colors ${
                      decision === value
                        ? "border-orange-500 bg-orange-50"
                        : "border-slate-200"
                    } ${
                      enabled
                        ? "cursor-pointer"
                        : "cursor-not-allowed opacity-50"
                    }`}
                  >
                    <input
                      type="radio"
                      name="review-decision"
                      value={value}
                      checked={decision === value}
                      disabled={!enabled}
                      onChange={() => {
                        setDecision(value);
                        setConfirmed(false);
                      }}
                      className="mt-1 h-4 w-4 accent-orange-600"
                    />

                    <div>
                      <p className="font-semibold">
                        {config.title}
                      </p>

                      <p className="mt-1 text-sm leading-6 text-slate-600">
                        {config.description}
                      </p>
                    </div>
                  </label>
                );
              }
            )}
          </fieldset>

          {decision === "modify" && (
            <div>
              <label
                htmlFor="replacement-overview"
                className="lm-label"
              >
                Replacement executive overview
              </label>

              <textarea
                id="replacement-overview"
                value={replacement}
                disabled={busy}
                maxLength={3000}
                rows={6}
                onChange={(event) => {
                  setReplacement(event.target.value);
                  setConfirmed(false);
                }}
                className="lm-input mt-2 w-full resize-y"
                placeholder="Enter the corrected overview supported by the verified evidence."
              />

              <p className="mt-1 text-xs text-slate-500">
                Minimum 20 characters.{" "}
                {replacement.length}/3000
              </p>

              <p className="mt-2 text-sm text-slate-600">
                Modification changes the overview only.
                It does not restore withheld findings.
              </p>
            </div>
          )}

          <div>
            <label
              htmlFor="review-note"
              className="lm-label"
            >
              Reviewer note
            </label>

            <textarea
              id="review-note"
              value={note}
              disabled={busy}
              maxLength={2000}
              rows={4}
              onChange={(event) => {
                setNote(event.target.value);
                setConfirmed(false);
              }}
              className="lm-input mt-2 w-full resize-y"
              placeholder="Explain the reason for your decision..."
            />

            <p className="mt-1 text-xs text-slate-500">
              Rejection requires at least 10 characters.{" "}
              {note.length}/2000
            </p>
          </div>

          <label className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <input
              type="checkbox"
              checked={confirmed}
              disabled={busy || !permitted(decision)}
              onChange={(event) =>
                setConfirmed(event.target.checked)
              }
              className="mt-1 h-4 w-4 shrink-0 accent-orange-600"
            />

            <span className="text-sm leading-6">
              I have inspected the available findings,
              supporting evidence and review reasons.
              I confirm the selected decision.
            </span>
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-5">
            <button
              type="button"
              disabled={
                busy || review.level === "senior"
              }
              onClick={onEscalate}
              className="lm-btn-secondary"
            >
              <ArrowUpRight className="h-4 w-4" />
              Escalate review
            </button>

            <button
              type="submit"
              disabled={!valid || busy}
              className={`${
                decision === "reject"
                  ? "lm-btn-danger"
                  : "lm-btn-primary"
              } disabled:cursor-not-allowed disabled:opacity-50`}
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <CheckCircle2 className="h-4 w-4" />
              )}

              {decision
                ? DECISIONS[decision].title
                : "Confirm decision"}
            </button>
          </div>
        </form>
      )}
    </Section>
  );
}

function ReviewHistory({ review }) {
  const events = array(review.events);

  return (
    <details className="lm-card">
      <summary className="flex cursor-pointer items-center gap-3 p-5 font-bold">
        <History className="h-5 w-5 text-orange-600" />

        Review activity ({events.length})
      </summary>

      <div className="divide-y divide-slate-100 border-t border-slate-100 px-5">
        {events.length === 0 && (
          <p className="py-5 text-sm text-slate-500">
            No activity records available.
          </p>
        )}

        {events.map((event, index) => (
          <div
            key={index}
            className="flex items-start gap-4 py-4"
          >
            <span className="mt-2 h-2.5 w-2.5 shrink-0 rounded-full bg-orange-500" />

            <div className="min-w-0 flex-1">
              <p className="font-semibold capitalize">
                {pretty(event.action)}
              </p>

              <p className="mt-1 break-all text-xs text-slate-500">
                Actor: {event.actor || "—"}
              </p>

              <p className="mt-1 text-xs text-slate-500">
                {formatDate(event.at)}
              </p>

              {event.code && (
                <p className="mt-1 break-words text-xs text-orange-700">
                  {pretty(event.code)}
                </p>
              )}
            </div>
          </div>
        ))}
      </div>
    </details>
  );
}

function QueueView({
  queue,
  overdue,
  loading,
  busy,
  onOpen,
  onRefresh,
  onEscalateOverdue,
}) {
  const [tab, setTab] = useState("pending");
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState("all");

  const source =
    tab === "overdue" ? overdue : queue;

  const query = search.trim().toLowerCase();

  const items = array(source).filter((item) => {
    const searchable = [
      item.review_id,
      item.document_id,
      item.workflow,
      item.priority,
      ...array(item.reasons),
      ...array(item.codes),
    ]
      .join(" ")
      .toLowerCase();

    return (
      (!query || searchable.includes(query)) &&
      (priority === "all" ||
        item.priority === priority)
    );
  });

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="lm-eyebrow">
            Human oversight
          </p>

          <h1 className="lm-page-title mt-2">
            Human review
          </h1>

          <p className="lm-page-description">
            Review flagged analyses before they are
            released to users.
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading || busy}
          className="lm-btn-secondary"
        >
          <RefreshCw
            className={`h-4 w-4 ${
              loading ? "animate-spin" : ""
            }`}
          />
          Refresh
        </button>
      </header>

      <div className="grid gap-4 sm:grid-cols-3">
        <Metric
          label="Loaded pending reviews"
          value={queue?.length}
          icon={Inbox}
        />

        <Metric
          label="Loaded high-priority reviews"
          value={
            queue?.filter(
              (item) => item.priority === "high"
            ).length
          }
          icon={AlertTriangle}
        />

        <Metric
          label="Loaded overdue reviews"
          value={overdue?.length}
          icon={Clock3}
        />
      </div>

      <section className="lm-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 p-5">
          <div className="flex gap-2">
            {["pending", "overdue"].map((value) => (
              <button
                key={value}
                type="button"
                disabled={busy}
                aria-pressed={tab === value}
                onClick={() => setTab(value)}
                className={`rounded-lg px-4 py-2 text-sm font-semibold capitalize ${
                  tab === value
                    ? "bg-orange-100 text-orange-800"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {value}
              </button>
            ))}
          </div>

          <button
            type="button"
            disabled={
              busy || loading || !overdue?.length
            }
            onClick={onEscalateOverdue}
            className="lm-btn-secondary"
          >
            <ArrowUpRight className="h-4 w-4" />
            Escalate overdue
          </button>
        </div>

        <div className="grid gap-3 border-b border-slate-100 p-5 sm:grid-cols-[1fr_180px]">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" />

            <input
              aria-label="Search reviews"
              value={search}
              onChange={(event) =>
                setSearch(event.target.value)
              }
              placeholder="Search review ID, workflow or reason..."
              className="lm-input w-full"
              style={{ paddingLeft: "2.5rem" }}
            />
          </div>

          <select
            aria-label="Filter priority"
            value={priority}
            onChange={(event) =>
              setPriority(event.target.value)
            }
            className="lm-input w-full"
          >
            <option value="all">
              All priorities
            </option>

            <option value="high">
              High priority
            </option>

            <option value="normal">
              Normal priority
            </option>
          </select>
        </div>

        {loading ? (
          <Loading message="Loading review requests..." />
        ) : source === null ? (
          <div className="p-10 text-center text-sm text-slate-500">
            Review queue unavailable. Refresh to retry.
          </div>
        ) : items.length === 0 ? (
          <div className="flex min-h-[240px] flex-col items-center justify-center gap-3 p-6 text-center">
            <Inbox className="h-10 w-10 text-slate-300" />

            <h3 className="font-bold">
              No matching review requests
            </h3>

            <p className="text-sm text-slate-500">
              {source.length
                ? "Change your search or priority filter."
                : "There are no requests in this queue."}
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {items.map((item) => (
              <button
                key={item.review_id}
                type="button"
                disabled={busy}
                onClick={() =>
                  onOpen(item.review_id)
                }
                className="flex w-full items-start gap-4 p-5 text-left transition-colors hover:bg-orange-50/50 disabled:opacity-50"
              >
                <div className="hidden h-12 w-12 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-600 sm:grid">
                  <FileText className="h-6 w-6" />
                </div>

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-bold capitalize">
                      {pretty(item.workflow)}
                    </h3>

                    <Status value={item.priority} />
                    <Status value={item.status} />
                  </div>

                  <p className="mt-2 break-words text-sm leading-6 text-slate-600">
                    {readable(
                      array(item.reasons)[0] ||
                        array(item.codes)[0] ||
                        "Administrator inspection required."
                    )}
                  </p>

                  <p className="mt-2 break-all text-xs text-slate-500">
                    Review ID: {item.review_id}
                  </p>

                  <p className="mt-1 text-xs text-slate-500">
                    Submitted:{" "}
                    {formatDate(item.created_at)}
                  </p>
                </div>

                <ChevronRight className="mt-3 h-5 w-5 shrink-0 text-slate-400" />
              </button>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function ReviewWorkspace({ accountId }) {
  const [queue, setQueue] = useState(null);
  const [overdue, setOverdue] = useState(null);

  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] =
    useState(false);

  const [selected, setSelected] = useState(null);
  const [selectedId, setSelectedId] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const mounted = useRef(false);
  const queueGeneration = useRef(0);
  const detailGeneration = useRef(0);
  const mutationLock = useRef(false);

  async function loadQueues() {
    const generation = ++queueGeneration.current;

    setLoading(true);

    try {
      const results = await Promise.allSettled([
        getReviewQueue(),
        getOverdueReviews(),
      ]);

      if (
        !mounted.current ||
        generation !== queueGeneration.current
      ) {
        return;
      }

      const [pendingResult, overdueResult] =
        results;

      const pendingValid =
        pendingResult.status === "fulfilled" &&
        Array.isArray(pendingResult.value);

      const overdueValid =
        overdueResult.status === "fulfilled" &&
        Array.isArray(overdueResult.value);

      setQueue(
        pendingValid ? pendingResult.value : null
      );

      setOverdue(
        overdueValid ? overdueResult.value : null
      );

      if (!pendingValid || !overdueValid) {
        setError(
          "One or more review queues could not be loaded."
        );
      }
    } catch (err) {
      if (
        mounted.current &&
        generation === queueGeneration.current
      ) {
        setError(
          err?.message ||
            "Unable to load review queues."
        );
      }
    } finally {
      if (
        mounted.current &&
        generation === queueGeneration.current
      ) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    mounted.current = true;

    loadQueues();

    return () => {
      mounted.current = false;
      queueGeneration.current += 1;
      detailGeneration.current += 1;
    };
  }, []);

  async function openReview(reviewId) {
    if (mutationLock.current) return;

    const generation =
      ++detailGeneration.current;

    setSelectedId(reviewId);
    setSelected(null);
    setDetailLoading(true);
    setError("");
    setNotice("");

    window.scrollTo({
      top: 0,
      behavior: "instant",
    });

    try {
      const detail =
        await getReviewDetail(reviewId);

      if (
        !mounted.current ||
        generation !== detailGeneration.current
      ) {
        return;
      }

      if (
        detail?.review?.review_id !== reviewId
      ) {
        throw new Error(
          "The returned review identity is invalid."
        );
      }

      setSelected(detail);
    } catch (err) {
      if (
        mounted.current &&
        generation === detailGeneration.current
      ) {
        setError(
          err?.message ||
            "Unable to retrieve review details."
        );
      }
    } finally {
      if (
        mounted.current &&
        generation === detailGeneration.current
      ) {
        setDetailLoading(false);
      }
    }
  }

  function closeReview() {
    if (mutationLock.current) return;

    detailGeneration.current += 1;

    setSelected(null);
    setSelectedId("");
    setDetailLoading(false);
    setError("");

    window.scrollTo({
      top: 0,
      behavior: "instant",
    });
  }

  async function mutate(action, successMessage) {
    if (mutationLock.current) return;

    mutationLock.current = true;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      await action();

      if (!mounted.current) return;

      detailGeneration.current += 1;

      setSelected(null);
      setSelectedId("");
      setDetailLoading(false);
      setNotice(successMessage);

      await loadQueues();
    } catch (err) {
      if (mounted.current) {
        setError(
          err?.message ||
            "The requested review operation failed."
        );
      }
    } finally {
      mutationLock.current = false;

      if (mounted.current) {
        setBusy(false);
      }
    }
  }

  function handleDecision(payload) {
    const id = selected?.review?.review_id;

    if (!id) return;

    return mutate(
      () => decideReview(id, payload),
      "Review decision successfully recorded."
    );
  }

  function handleEscalate() {
    const id = selected?.review?.review_id;

    if (
      !id ||
      !window.confirm("Escalate this review request?")
    ) {
      return;
    }

    return mutate(
      () => escalateReview(id),
      "Review escalation successfully recorded."
    );
  }

  function handleEscalateOverdue() {
    if (
      !overdue?.length ||
      !window.confirm(
        "Escalate eligible overdue review requests?"
      )
    ) {
      return;
    }

    return mutate(
      () => escalateOverdueReviews(),
      "Overdue escalation request completed."
    );
  }

  const review = selected?.review;

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6">
      {error && (
        <Message error>{error}</Message>
      )}

      {notice && <Message>{notice}</Message>}

      {!selectedId ? (
        <QueueView
          queue={queue}
          overdue={overdue}
          loading={loading}
          busy={busy}
          onOpen={openReview}
          onRefresh={() => {
            setError("");
            loadQueues();
          }}
          onEscalateOverdue={
            handleEscalateOverdue
          }
        />
      ) : (
        <>
          <button
            type="button"
            disabled={busy}
            onClick={closeReview}
            className="lm-btn-secondary"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to review queue
          </button>

          {detailLoading ? (
            <section className="lm-card">
              <Loading message="Retrieving analysis and supporting evidence..." />
            </section>
          ) : !selected ? (
            <section className="lm-card space-y-4 p-8 text-center">
              <p className="font-semibold">
                Review details unavailable
              </p>

              <button
                type="button"
                onClick={() =>
                  openReview(selectedId)
                }
                className="lm-btn-secondary"
              >
                <RefreshCw className="h-4 w-4" />
                Retry
              </button>
            </section>
          ) : (
            <>
              <header className="lm-hero overflow-hidden rounded-2xl p-6 text-white sm:p-8">
                <p className="text-xs font-bold uppercase tracking-widest text-orange-400">
                  Administrator review workspace
                </p>

                <h1 className="mt-3 break-words text-2xl font-black sm:text-3xl">
                  {selected.brief?.document_name ||
                    pretty(review.workflow)}
                </h1>

                <div className="mt-4 flex flex-wrap gap-2">
                  <Status value={review.status} />
                  <Status value={review.priority} />
                </div>

                <p className="mt-4 text-sm leading-6 text-zinc-300">
                  Inspect the review reasons, proposed
                  findings and evidence before recording
                  your decision.
                </p>

                <details className="mt-5 border-t border-white/10 pt-4">
                  <summary className="cursor-pointer text-sm font-semibold text-zinc-300">
                    Review information
                  </summary>

                  <div className="mt-3 space-y-2 break-all text-xs leading-6 text-zinc-300">
                    <p>
                      Review ID: {review.review_id}
                    </p>

                    <p>Job ID: {review.job_id}</p>

                    <p>
                      Submitted:{" "}
                      {formatDate(review.created_at)}
                    </p>

                    <p>
                      Escalation tier:{" "}
                      {pretty(review.level)}
                    </p>
                  </div>
                </details>
              </header>

              <ReviewReasons review={review} />

              <div className="grid min-w-0 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
                <div className="space-y-4 min-w-0">
                  <section className="lm-card p-5">
                    <h2 className="text-lg font-bold">Review checklist</h2>
                    <p className="mt-2 text-sm leading-6 text-slate-600">Inspect the proposed findings and supporting evidence before confirming the release decision.</p>
                    <div className="mt-4 flex flex-wrap gap-2">
                      <a href="#review-findings" className="lm-btn-secondary">View findings</a>
                      <a href="#review-evidence" className="lm-btn-secondary">Inspect evidence</a>
                    </div>
                  </section>
                  <DecisionPanel
                    key={review.review_id}
                    detail={selected}
                    accountId={accountId}
                    busy={busy}
                    onDecision={handleDecision}
                    onEscalate={handleEscalate}
                  />
                </div>
                <div className="min-w-0 space-y-5">
                  <div id="review-findings" className="scroll-mt-24">
                    <Findings detail={selected} />
                  </div>
                  <div id="review-evidence" className="scroll-mt-24">
                    <EvidenceInspection detail={selected} />
                  </div>
                </div>
              </div>

              <ReviewHistory review={review} />

              <footer className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs leading-6 text-slate-500">
                <LockKeyhole className="mt-1 h-4 w-4 shrink-0 text-orange-600" />

                Restricted administrator workspace.
                Unreleased analysis and evidence must
                remain confidential. All decisions
                remain subject to backend authorization
                and validation.
              </footer>
            </>
          )}
        </>
      )}
    </main>
  );
}

export default function HumanReviewPage() {
  const { user, loading } = useAuth();

  if (loading) {
    return <Loading />;
  }

  if (user?.role !== "admin") {
    return (
      <section className="lm-card flex min-h-[280px] flex-col items-center justify-center gap-4 p-6 text-center">
        <LockKeyhole className="h-9 w-9 text-orange-600" />

        <h1 className="text-lg font-bold">
          Administrator access required
        </h1>

        <p className="text-sm text-slate-500">
          You do not have permission to access
          the human review workspace.
        </p>
      </section>
    );
  }

  const accountId =
    user.user_id || user.id || "";

  return (
    <ReviewWorkspace
      key={accountId || user.email || "admin"}
      accountId={accountId}
    />
  );
}