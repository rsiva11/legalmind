from pathlib import Path

path = Path("frontend/src/pages/HumanReviewPage.jsx")

source = path.read_text(encoding="utf-8")

summary_component = '''
function CompactReviewSummary({ detail }) {
  const review = detail.review;
  const brief = detail.brief || {};
  const state = detail.job?.result;

  const reasons = array(review.reasons);
  const codes = array(review.codes);
  const withheld = array(brief.withheld_items);
  const risks = array(state?.risk?.findings);
  const verification = state?.verification;

  const riskLevel = brief.risk_level
    ? pretty(brief.risk_level)
    : "Not assessed";

  const riskAssessed =
    Boolean(brief.risk_level) &&
    !["not assessed", "unknown", "unavailable"]
      .includes(riskLevel.toLowerCase());

  const pending = review.status === "pending";

  const releaseStatus = {
    pending: "On hold",
    approved: "Release authorized",
    modified: "Release authorized with modification",
    rejected: "Release denied",
  }[review.status] || "Unknown";

  return (
    <Section
      number="1"
      title="Review summary"
      description="Review the release status and issues requiring administrator attention."
    >
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase text-slate-500">
            Risk assessment
          </p>
          <p className="mt-2 break-words text-lg font-bold capitalize">
            {riskLevel}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase text-slate-500">
            Release status
          </p>
          <p className="mt-2 break-words text-lg font-bold">
            {releaseStatus}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase text-slate-500">
            Risk points
          </p>
          <p className="mt-2 text-lg font-bold tabular-nums">
            {riskAssessed
              ? brief.risk_points ?? "Unavailable"
              : "Not assessed"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 p-4">
          <p className="text-xs font-semibold uppercase text-slate-500">
            Withheld findings
          </p>
          <p className="mt-2 text-lg font-bold tabular-nums">
            {Array.isArray(brief.withheld_items)
              ? withheld.length
              : "Unavailable"}
          </p>
        </div>
      </div>

      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
        <div className="flex items-start gap-3">
          <AlertTriangle
            className="mt-0.5 h-5 w-5 shrink-0 text-amber-700"
          />

          <div className="min-w-0 flex-1">
            <h3 className="font-bold text-amber-900">
              {pending
                ? "Administrator review required"
                : "Review decision recorded"}
            </h3>

            <p className="mt-1 text-sm leading-6 text-amber-800">
              {pending
                ? "The analysis is held until an authorized review decision is recorded."
                : "A decision has already been recorded for this analysis."}
            </p>

            {reasons.length > 0 ? (
              <ul className="mt-3 list-disc space-y-1 pl-5 text-sm leading-6 text-amber-900">
                {reasons.slice(0, 2).map((reason, index) => (
                  <li key={index} className="break-words">
                    {readable(reason)}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-amber-800">
                No explanatory review reasons were returned.
              </p>
            )}

            {reasons.length > 2 && (
              <p className="mt-2 text-xs font-semibold text-amber-800">
                {reasons.length - 2} additional review reasons
                available in the detailed review records.
              </p>
            )}
          </div>
        </div>
      </div>

      {!state && (
        <Message error>
          The underlying analysis record is unavailable.
          Approval cannot proceed.
        </Message>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-xl bg-slate-50 p-3">
          <p className="text-xs font-semibold text-slate-500">
            Verification result
          </p>

          <p className="mt-1 text-sm font-bold capitalize">
            {verification?.result
              ? pretty(verification.result)
              : "Unavailable"}
          </p>
        </div>

        <div className="rounded-xl bg-slate-50 p-3">
          <p className="text-xs font-semibold text-slate-500">
            Recorded risk findings
          </p>

          <p className="mt-1 text-sm font-bold">
            {Array.isArray(state?.risk?.findings)
              ? risks.length
              : "Unavailable"}
          </p>
        </div>
      </div>

      {codes.length > 0 && (
        <details className="rounded-xl border border-slate-200">
          <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">
            Review codes ({codes.length})
          </summary>

          <div className="flex flex-wrap gap-2 border-t border-slate-100 p-4">
            {codes.map((code, index) => (
              <span
                key={index}
                className="break-all rounded-lg bg-slate-100 px-2 py-1 font-mono text-xs"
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

function DetailedReviewRecords({ detail }) {
  return (
    <details className="lm-card overflow-hidden">
      <summary className="flex cursor-pointer items-center gap-3 p-5">
        <FileText className="h-5 w-5 shrink-0 text-orange-600" />

        <div className="min-w-0 flex-1">
          <p className="font-bold text-slate-900">
            Detailed analysis and evidence
          </p>

          <p className="mt-1 text-xs leading-5 text-slate-500">
            Inspect the complete review reasons, document overview,
            key facts, risks, compliance and verification records.
          </p>
        </div>
      </summary>

      <div className="space-y-4 border-t border-slate-100 p-4">
        <ReviewReasons review={detail.review} />

        <Findings detail={detail} />

        <EvidenceInspection detail={detail} />
      </div>
    </details>
  );
}

'''

old_workspace = '''              <ReviewReasons review={review} />

              <Findings detail={selected} />

              <EvidenceInspection
                detail={selected}
              />

              <DecisionPanel
                key={review.review_id}
                detail={selected}
                accountId={accountId}
                busy={busy}
                onDecision={handleDecision}
                onEscalate={handleEscalate}
              />

              <ReviewHistory review={review} />'''

new_workspace = '''              <CompactReviewSummary
                detail={selected}
              />

              <DecisionPanel
                key={review.review_id}
                detail={selected}
                accountId={accountId}
                busy={busy}
                onDecision={handleDecision}
                onEscalate={handleEscalate}
              />

              <DetailedReviewRecords
                detail={selected}
              />

              <ReviewHistory review={review} />'''

def replace_once(content, old, new):
    if content.count(old) != 1:
        raise RuntimeError(
            f"Expected exactly one matching block: {old[:100]}"
        )

    return content.replace(old, new, 1)


if "function CompactReviewSummary(" in source:
    raise RuntimeError("Human review optimization already applied.")

source = replace_once(
    source,
    "function DecisionPanel({",
    summary_component + "function DecisionPanel({",
)

source = replace_once(
    source,
    old_workspace,
    new_workspace,
)

source = replace_once(
    source,
    'number="4"\n      title="Record your decision"',
    'number="2"\n      title="Review decision"',
)

source = replace_once(
    source,
    '''title: "Approve analysis",''',
    '''title: "Approve",''',
)

source = replace_once(
    source,
    '''title: "Modify overview and approve",''',
    '''title: "Modify and approve",''',
)

source = replace_once(
    source,
    '''title: "Reject analysis",''',
    '''title: "Reject",''',
)

source = replace_once(
    source,
    '''disabled={busy}
            className="space-y-3"''',
    '''disabled={busy}
            className="grid gap-3 md:grid-cols-3"''',
)

source = replace_once(
    source,
    '''maxLength={2000}
              rows={4}''',
    '''maxLength={2000}
              rows={2}''',
)

path.write_text(source, encoding="utf-8")

print(f"Successfully updated: {path}")