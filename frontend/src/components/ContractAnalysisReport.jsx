
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";

import { Link } from "react-router-dom";

import {
  Activity,
  AlertCircle,
  ArrowRight,
  BookOpen,
  Building2,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  Clock3,
  FileDown,
  FileText,
  Fingerprint,
  Info,
  ListChecks,
  Loader2,
  RefreshCw,
  Scale,
  Search,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import {
  downloadReportPdf,
  downloadReportMarkdown,
} from "../api/analysis";
import {
  riskTitle, riskOutcome, riskReason, readerRiskGap, readerRiskLine,
} from "../utils/riskPresentation";

import OrchestrationPipeline from "./OrchestrationPipeline";
import LiveAgentPipeline from "./LiveAgentPipeline";


/* -------------------------------------------------------------------------- */
/* Configuration                                                              */
/* -------------------------------------------------------------------------- */

const TABS = [
  {
    id: "overview",
    label: "Executive overview",
    icon: FileText,
  },
  {
    id: "facts",
    label: "Contract facts",
    icon: Building2,
  },
  {
    id: "risks",
    label: "Risk assessment",
    icon: ShieldAlert,
  },
  {
    id: "compliance",
    label: "Compliance",
    icon: ShieldCheck,
  },
  {
    id: "evidence",
    label: "Verification",
    icon: Fingerprint,
  },
  {
    id: "recommendations",
    label: "Recommendations",
    icon: ListChecks,
  },
  {
    id: "technical",
    label: "Analysis details",
    icon: Activity,
  },
];

const COMMERCIAL_FIELDS = [
  "Effective date:",
  "Term or expiry:",
  "Termination notice:",
  "Breach cure period:",
  "Non-renewal notice:",
  "Payment terms:",
  "Governing law:",
];

const FACT_GROUPS = [
  {
    id: "parties",
    title: "Contracting parties",
    description:
      "Parties identified in the verified contract information.",
  },
  {
    id: "commercial",
    title: "Commercial and legal terms",
    description:
      "Dates, duration, payment terms, notice periods and governing law.",
  },
  {
    id: "clauses",
    title: "Material contract provisions",
    description:
      "Contract clauses supported by released evidence references.",
  },
  {
    id: "obligations",
    title: "Responsibilities and obligations",
    description:
      "Recorded contractual duties and applicable deadlines.",
  },
  {
    id: "other",
    title: "Other contract information",
    description:
      "Additional verified contractual details.",
  },
];

const DISCLAIMER =
  "This report is an automated assessment of available contract information. " +
  "It is not a legal opinion, certification of compliance, or guarantee of enforceability. " +
  "Material contractual decisions should be reviewed by a qualified legal professional.";


/* -------------------------------------------------------------------------- */
/* Data utilities                                                             */
/* -------------------------------------------------------------------------- */

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function cleanText(value) {
  return typeof value === "string"
    ? value.trim()
    : "";
}

function humanize(value) {
  const text = cleanText(value);

  if (!text) return "Unavailable";

  return text
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) =>
      character.toUpperCase()
    );
}

function uniqueStrings(values) {
  const result = [];
  const seen = new Set();

  for (const value of asArray(values)) {
    const text = cleanText(value);

    if (!text) continue;

    const key = text
      .replace(/\s+/g, " ")
      .toLowerCase();

    if (seen.has(key)) continue;

    seen.add(key);
    result.push(text);
  }

  return result;
}

function normalizeLines(values) {
  const unique = new Map();

  for (const value of asArray(values)) {
    const text = cleanText(
      typeof value === "string"
        ? value
        : value?.text
    );

    if (!text) continue;

    const citations = uniqueStrings(
      value?.citations
    );

    const key = text
      .replace(/\s+/g, " ")
      .toLowerCase();

    const existing = unique.get(key);

    if (existing) {
      existing.citations = uniqueStrings([
        ...existing.citations,
        ...citations,
      ]);

      continue;
    }

    unique.set(key, {
      text,
      citations,
    });
  }

  return [...unique.values()];
}

function groupFacts(lines) {
  const groups = {
    parties: [],
    commercial: [],
    clauses: [],
    obligations: [],
    other: [],
  };

  for (const line of normalizeLines(lines)) {
    const text = line.text;

    if (text.startsWith("Party:")) {
      groups.parties.push(line);
    } else if (
      COMMERCIAL_FIELDS.some((field) =>
        text.startsWith(field)
      )
    ) {
      groups.commercial.push(line);
    } else if (
      text.startsWith("Obligation of ")
    ) {
      groups.obligations.push(line);
    } else if (text.includes(" clause:")) {
      groups.clauses.push(line);
    } else {
      groups.other.push(line);
    }
  }

  return groups;
}

function getEvidencePages(citations) {
  const pages = new Set();

  for (const citation of asArray(citations)) {
    const matches = citation.matchAll(
      /\bp\.(\d+)\b/gi
    );

    for (const match of matches) {
      pages.add(Number(match[1]));
    }
  }

  return [...pages].sort((a, b) => a - b);
}

function formatNumber(value) {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value)
  ) {
    return "Unavailable";
  }

  return new Intl.NumberFormat().format(value);
}

function formatCoverage(value) {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < 0 ||
    value > 1
  ) {
    return "Unavailable";
  }

  return `${Math.round(value * 100)}%`;
}

function formatDuration(value) {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return "Unavailable";
  }

  return `${(value / 1000).toFixed(2)} s`;
}

function formatCost(value) {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return "Unavailable";
  }

  return `USD ${value.toFixed(6)}`;
}

function isVerifiedSummary(summary) {
  return Boolean(
    summary &&
    summary.status !== "unverified" &&
    summary.verification_result !== "fail"
  );
}

function getRiskPresentation(summary) {
  if (!isVerifiedSummary(summary)) {
    return {
      label: "Not verified",
      tone: "danger",
    };
  }

  const risk = summary.risk;

  if (!risk || risk.level === "not_assessed") {
    return {
      label: "Not assessed",
      tone: "warning",
    };
  }

  if (!risk.complete) {
    return {
      label: "Incomplete",
      tone: "warning",
    };
  }

  return {
    label: humanize(risk.level),
    tone:
      ["high", "critical"].includes(risk.level)
        ? "danger"
        : risk.level === "medium"
          ? "warning"
          : "neutral",
  };
}

function riskDescription(summary) {
  if (!isVerifiedSummary(summary)) {
    return (
      "A reliable risk assessment cannot be presented " +
      "because the analysis did not pass verification."
    );
  }

  const risk = summary.risk;

  if (!risk) {
    return "Risk assessment is unavailable.";
  }

  if (risk.level === "not_assessed") {
    return (
      "The available verified information is insufficient " +
      "to determine a reliable contract risk classification."
    );
  }

  if (!risk.complete) {
    return (
      `The assessed rules produced a minimum recorded risk ` +
      `level of ${humanize(risk.level).toLowerCase()}, ` +
      `with ${risk.total_points} risk points and ` +
      `${formatCoverage(risk.coverage)} assessment coverage. ` +
      "Unassessed provisions may introduce additional risks. " +
      "This result does not establish overall contract safety."
    );
  }

  return (
    `The configured risk rules produced a ` +
    `${humanize(risk.level).toLowerCase()} classification ` +
    `with ${risk.total_points} recorded risk points. ` +
    "This classification is limited to the configured assessment rules."
  );
}

function groupCompliance(lines) {
  const groups = {
    met: [],
    unmet: [],
    other: [],
  };

  for (const line of normalizeLines(lines)) {
    if (line.text.startsWith("Not met:")) {
      groups.unmet.push(line);
    } else if (line.text.startsWith("Met:")) {
      groups.met.push(line);
    } else {
      groups.other.push(line);
    }
  }

  return groups;
}

function complianceDescription(summary) {
  if (!isVerifiedSummary(summary)) {
    return (
      "Compliance conclusions are unavailable because " +
      "the analysis did not pass verification."
    );
  }

  const groups = groupCompliance(
    summary.compliance
  );

  const total =
    groups.met.length +
    groups.unmet.length +
    groups.other.length;

  if (!total) {
    return (
      "No verified compliance conclusions are available. " +
      "This does not establish either compliance or non-compliance."
    );
  }

  return (
    `${groups.met.length} policy check(s) were recorded as met ` +
    `and ${groups.unmet.length} as not met.` +
    (
      groups.other.length
        ? ` ${groups.other.length} additional observation(s) were recorded.`
        : ""
    ) +
    " These results do not certify statutory compliance."
  );
}

function resolveOverview(summary) {
  if (!isVerifiedSummary(summary)) {
    return (
      "The analysis could not be verified. Substantive " +
      "contract findings are not presented."
    );
  }

  const lines = normalizeLines([
    ...asArray(summary.key_facts),
    ...asArray(summary.compliance),
    ...asArray(summary.risk?.lines),
    ...asArray(summary.suggestions),
  ]);

  const pagesByLabel = new Map();

  for (const line of lines) {
    for (const citation of line.citations) {
      const match = citation.match(
        /^(E\d+)\s+p\.(\d+)$/
      );

      if (!match) continue;

      const [, label, page] = match;

      if (!pagesByLabel.has(label)) {
        pagesByLabel.set(label, new Set());
      }

      pagesByLabel.get(label).add(Number(page));
    }
  }

  return (
    cleanText(summary.overview) ||
    "No executive overview is available."
  ).replace(
    /\[(E\d+)\]/g,
    (original, label) => {
      const pages = pagesByLabel.get(label);

      if (!pages?.size) return original;

      return (
        `(Page ${[...pages]
          .sort((a, b) => a - b)
          .join(", ")}; ${label})`
      );
    }
  );
}

function getRecommendations(result) {
  const verified = isVerifiedSummary(
    result.summary
  );

  const recommendations = asArray(
    result.recommendations
  ).filter((item) =>
    verified ||
    (
      item?.source === "review" &&
      item?.code === "verification_failed"
    )
  );

  const seen = new Set();

  return recommendations.filter((item) => {
    const text = cleanText(item?.text);

    if (!text) return false;

    const key = text
      .replace(/\s+/g, " ")
      .toLowerCase();

    if (seen.has(key)) return false;

    seen.add(key);
    return true;
  });
}

function groupReferences(references) {
  const groups = new Map();

  for (const reference of asArray(references)) {
    const title =
      cleanText(reference?.source_title) ||
      "Reference source";

    const url = cleanText(
      reference?.source_url
    );

    const key = JSON.stringify([title, url]);

    if (!groups.has(key)) {
      groups.set(key, {
        title,
        url,
        pages: new Set(),
      });
    }

    if (
      Number.isInteger(reference?.page_number) &&
      reference.page_number >= 0
    ) {
      groups.get(key).pages.add(
        reference.page_number
      );
    }
  }

  return [...groups.values()].map((item) => ({
    ...item,
    pages: [...item.pages].sort((a, b) => a - b),
  }));
}

function safeReferenceUrl(value) {
  try {
    const url = new URL(value);

    if (
      url.protocol !== "https:" &&
      url.protocol !== "http:"
    ) {
      return null;
    }

    if (url.username || url.password) {
      return null;
    }

    return url.href;
  } catch {
    return null;
  }
}


/* -------------------------------------------------------------------------- */
/* Shared interface components                                                */
/* -------------------------------------------------------------------------- */

const TONE_STYLES = {
  neutral:
    "border-slate-200 bg-white text-slate-700",

  success:
    "border-emerald-200 bg-emerald-50 text-emerald-800",

  warning:
    "border-amber-200 bg-amber-50 text-amber-900",

  danger:
    "border-red-200 bg-red-50 text-red-800",

  info:
    "border-blue-200 bg-blue-50 text-blue-900",
};

function SectionHeading({
  icon: Icon,
  title,
  description,
}) {
  return (
    <div className="mb-5">
      <div className="flex items-center gap-3">
        {Icon && (
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-slate-200 bg-slate-50">
            <Icon
              aria-hidden="true"
              className="h-5 w-5 text-slate-700"
            />
          </div>
        )}

        <h3 className="text-xl font-extrabold tracking-tight text-zinc-950">
          {title}
        </h3>
      </div>

      {description && (
        <p className="mt-3 text-sm leading-7 text-slate-500">
          {description}
        </p>
      )}
    </div>
  );
}

function EmptyState({ message }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center">
      <Info
        aria-hidden="true"
        className="mx-auto mb-3 h-5 w-5 text-slate-400"
      />

      <p className="text-sm leading-6 text-slate-600">
        {message}
      </p>
    </div>
  );
}

function Notice({
  title,
  children,
  tone = "warning",
}) {
  const Icon =
    tone === "danger"
      ? ShieldAlert
      : tone === "success"
        ? CheckCircle2
        : Info;

  return (
    <div
      className={`rounded-xl border p-4 ${
        TONE_STYLES[tone] ||
        TONE_STYLES.neutral
      }`}
    >
      <div className="flex items-start gap-3">
        <Icon
          aria-hidden="true"
          className="mt-0.5 h-5 w-5 shrink-0"
        />

        <div className="min-w-0 flex-1">
          {title && (
            <h4 className="text-sm font-bold">
              {title}
            </h4>
          )}

          <div className="mt-1 break-words text-sm leading-7">
            {children}
          </div>
        </div>
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  description,
  tone = "neutral",
}) {
  const valueColor = {
    neutral: "text-zinc-950",
    success: "text-emerald-700",
    warning: "text-amber-800",
    danger: "text-red-700",
    info: "text-blue-800",
  }[tone] || "text-zinc-950";

  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs font-semibold text-slate-500">
        {label}
      </p>

      <p
        className={`mt-3 break-words text-xl font-extrabold tracking-tight tabular-nums ${valueColor}`}
      >
        {value ?? "Unavailable"}
      </p>

      {description && (
        <p className="mt-2 text-xs leading-5 text-slate-500">
          {description}
        </p>
      )}
    </div>
  );
}

function DataTable({
  headers,
  rows,
  caption,
}) {
  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full border-collapse text-left text-sm">
        {caption && (
          <caption className="sr-only">
            {caption}
          </caption>
        )}

        <thead className="bg-slate-50">
          <tr>
            {headers.map((header, index) => (
              <th
                key={`${header}-${index}`}
                scope="col"
                className="border-b border-slate-200 px-4 py-3 text-xs font-bold text-slate-600"
              >
                {header}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {rows.map((row, rowIndex) => (
            <tr
              key={rowIndex}
              className="align-top hover:bg-slate-50/60"
            >
              {row.map((cell, columnIndex) => (
                <td
                  key={columnIndex}
                  className="break-words px-4 py-3 leading-6 text-slate-700"
                >
                  {cell ?? "Unavailable"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TextBlock({ title, children }) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-5">
      <h4 className="text-sm font-bold text-zinc-950">
        {title}
      </h4>

      <div className="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-slate-700">
        {children}
      </div>
    </article>
  );
}


/* -------------------------------------------------------------------------- */
/* Evidence presentation                                                      */
/* -------------------------------------------------------------------------- */

function EvidenceReferences({ citations }) {
  const references = uniqueStrings(citations);
  const pages = getEvidencePages(references);

  if (!references.length) {
    return (
      <p className="mt-3 text-xs text-slate-500">
        Evidence reference not recorded.
      </p>
    );
  }

  return (
    <details className="group mt-3 border-t border-slate-100 pt-3">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 rounded-md text-xs font-semibold text-slate-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-orange-500">
        <span className="flex flex-wrap items-center gap-2">
          <Fingerprint
            aria-hidden="true"
            className="h-4 w-4"
          />

          {pages.length
            ? `${pages.length === 1 ? "Page" : "Pages"} ${pages.join(", ")}`
            : "Evidence references"}

          <span className="font-normal text-slate-400">
            · {references.length} reference(s)
          </span>
        </span>

        <ChevronDown
          aria-hidden="true"
          className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180"
        />
      </summary>

      <div className="mt-3 flex flex-wrap gap-2">
        {references.map((reference) => (
          <span
            key={reference}
            className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-xs text-slate-600"
          >
            {reference}
          </span>
        ))}
      </div>

      <p className="mt-3 text-xs leading-5 text-slate-500">
        References identify supporting passages in the
        analyzed document. Consult the original contract
        for the complete wording.
      </p>
    </details>
  );
}

function EvidenceCard({
  line,
  tone = "neutral",
}) {
  const borderColor = {
    neutral: "border-l-slate-300",
    success: "border-l-emerald-500",
    warning: "border-l-amber-500",
    danger: "border-l-red-500",
  }[tone] || "border-l-slate-300";

  return (
    <article
      className={`rounded-xl border border-slate-200 border-l-4 bg-white p-4 ${borderColor}`}
    >
      <p className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-700">
        {line.text}
      </p>

      <EvidenceReferences
        citations={line.citations}
      />
    </article>
  );
}

function EvidenceList({
  lines,
  tone = "neutral",
  emptyMessage = "No released findings are available.",
}) {
  const normalized = normalizeLines(lines);

  if (!normalized.length) {
    return <EmptyState message={emptyMessage} />;
  }

  return (
    <div className="space-y-3">
      {normalized.map((line) => (
        <EvidenceCard
          key={line.text}
          line={line}
          tone={tone}
        />
      ))}
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Unreleased analysis states                                                 */
/* -------------------------------------------------------------------------- */

function StatusPanel({
  result,
  error,
  onRefresh,
  isAdmin,
}) {
  if (error) {
    return (
      <div role="alert">
        <Notice
          title="Unable to retrieve analysis"
          tone="danger"
        >
          {cleanText(error) ||
            "The analysis status could not be retrieved."}
        </Notice>

        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            className="lm-btn-secondary mt-4"
          >
            <RefreshCw className="h-4 w-4" />
            Retry
          </button>
        )}
      </div>
    );
  }

  if (
    !result ||
    result.status === "running"
  ) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="rounded-xl border border-slate-200 bg-slate-50 p-6"
      >
        <div className="flex items-start gap-4">
          <div className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-orange-100 text-orange-700">
            <Loader2 className="h-6 w-6 animate-spin motion-reduce:animate-none" />
          </div>

          <div>
            <h3 className="font-bold text-zinc-950">
              {result
                ? "Contract analysis in progress"
                : "Retrieving analysis status"}
            </h3>

            <p className="mt-2 text-sm leading-7 text-slate-600">
              The server is processing the request.
              Verified findings will become available
              after processing and any required review.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (result.status === "pending_review") {
    return (
      <div role="status">
        <Notice title="Awaiting human review">
          {result.notice ||
            "This analysis requires administrator review before release."}

          <p className="mt-2">
            Report content and downloads remain unavailable
            until the server authorizes release.
          </p>
        </Notice>

        <div className="mt-4 flex flex-wrap gap-3">
          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              className="lm-btn-secondary"
            >
              <RefreshCw className="h-4 w-4" />
              Check review status
            </button>
          )}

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

  if (result.status === "released") {
    return (
      <div role="alert">
        <Notice
          title="Report data unavailable"
          tone="danger"
        >
          The server marked this analysis as released,
          but the required summary data is missing or
          does not match the requested report.
        </Notice>

        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            className="lm-btn-secondary mt-4"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh report
          </button>
        )}
      </div>
    );
  }

  return (
    <div role="status">
      <Notice
        title={
          result.status === "rejected"
            ? "Analysis not approved"
            : "Analysis unavailable"
        }
        tone="danger"
      >
        {result.notice ||
          "This analysis is not available for release."}

        {result.reviewer_note && (
          <p className="mt-3 whitespace-pre-wrap break-words">
            Review note: {result.reviewer_note}
          </p>
        )}
      </Notice>

      {onRefresh && (
        <button
          type="button"
          onClick={onRefresh}
          className="lm-btn-secondary mt-4"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh status
        </button>
      )}
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Executive overview                                                         */
/* -------------------------------------------------------------------------- */

function ExecutiveOverview({
  summary,
  verification,
  verified,
}) {
  const groups = groupFacts(
    verified ? summary.key_facts : []
  );

  return (
    <div className="space-y-5">
      <SectionHeading
        icon={FileText}
        title="Executive summary"
        description="Contract overview, principal terms and assessment conclusions."
      />

      <TextBlock title="Contract overview">
        {resolveOverview(summary)}
      </TextBlock>

      {verified && groups.parties.length > 0 && (
        <section>
          <h4 className="mb-3 text-sm font-bold">
            Identified contracting parties
          </h4>

          <EvidenceList lines={groups.parties} />
        </section>
      )}

      {verified && groups.commercial.length > 0 && (
        <section>
          <h4 className="mb-3 text-sm font-bold">
            Principal commercial and legal terms
          </h4>

          <EvidenceList
            lines={groups.commercial}
          />
        </section>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        <TextBlock title="Risk assessment conclusion">
          {riskDescription(summary)}
        </TextBlock>

        <TextBlock title="Compliance assessment conclusion">
          {complianceDescription(summary)}
        </TextBlock>
      </div>

      <TextBlock title="Evidence and assessment limitations">
        {verification
          ? (
            <>
              <p>
                The verification process recorded{" "}
                {formatNumber(
                  verification.withheld_count
                )}{" "}
                withheld finding(s).
              </p>

              {!verification.semantic_checked && (
                <p className="mt-3">
                  Semantic verification was not performed.
                  Evidence validation is not independent
                  confirmation of legal meaning.
                </p>
              )}
            </>
          )
          : (
            <p>
              Detailed verification metadata is unavailable.
            </p>
          )}

        {asArray(summary.could_not_confirm).length > 0
          ? (
            <p className="mt-3">
              Some contractual information requires further
              confirmation. See the Verification section
              for the recorded unresolved items.
            </p>
          )
          : (
            <p className="mt-3">
              No additional unresolved items were recorded.
              This does not establish that every contract
              provision was assessed.
            </p>
          )}
      </TextBlock>
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Contract facts                                                             */
/* -------------------------------------------------------------------------- */

function ContractFacts({ summary, verified }) {
  const [query, setQuery] = useState("");

  const groups = useMemo(
    () => groupFacts(
      verified ? summary.key_facts : []
    ),
    [summary.key_facts, verified]
  );

  const total = Object.values(groups)
    .reduce(
      (count, lines) => count + lines.length,
      0
    );

  const search = query.trim().toLowerCase();

  const filteredGroups = FACT_GROUPS.map(
    (group) => ({
      ...group,
      lines: groups[group.id].filter((line) =>
        !search ||
        line.text.toLowerCase().includes(search) ||
        line.citations.some((citation) =>
          citation.toLowerCase().includes(search)
        )
      ),
    })
  );

  const visibleCount = filteredGroups.reduce(
    (count, group) =>
      count + group.lines.length,
    0
  );

  return (
    <div className="space-y-6">
      <SectionHeading
        icon={Building2}
        title="Key contract facts"
        description="Released contractual information organized by subject, with supporting evidence references."
      />

      {!verified || !total ? (
        <EmptyState message="No verified contract facts are available." />
      ) : (
        <>
          <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="relative w-full sm:max-w-md">
              <Search
                aria-hidden="true"
                className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              />

              <input
                type="search"
                aria-label="Search contract facts"
                value={query}
                onChange={(event) =>
                  setQuery(event.target.value)
                }
                placeholder="Search facts, clauses or evidence..."
                className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-10 pr-3 text-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-100"
              />
            </div>

            <p
              aria-live="polite"
              className="shrink-0 text-xs font-semibold text-slate-500"
            >
              {visibleCount} of {total} entries
            </p>
          </div>

          {!visibleCount && (
            <EmptyState message="No contract facts match your search." />
          )}

          {filteredGroups.map((group) =>
            group.lines.length > 0 ? (
              <section
                key={group.id}
                className="space-y-3"
              >
                <div className="border-b border-slate-200 pb-3">
                  <h4 className="font-bold text-zinc-950">
                    {group.title}
                  </h4>

                  <p className="mt-1 text-xs leading-5 text-slate-500">
                    {group.description}
                  </p>
                </div>

                <EvidenceList
                  lines={group.lines}
                />
              </section>
            ) : null
          )}
        </>
      )}
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Risk assessment                                                            */
/* -------------------------------------------------------------------------- */

function CoverageIndicator({ coverage }) {
  const valid =
    typeof coverage === "number" &&
    Number.isFinite(coverage) &&
    coverage >= 0 &&
    coverage <= 1;

  if (!valid) {
    return (
      <EmptyState message="Risk coverage metadata is unavailable." />
    );
  }

  const percentage = Math.round(coverage * 100);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm font-semibold">
          Configured risk rule coverage
        </p>

        <p className="text-lg font-extrabold tabular-nums">
          {percentage}%
        </p>
      </div>

      <div
        role="progressbar"
        aria-label="Risk assessment coverage"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percentage}
        className="mt-4 h-3 overflow-hidden rounded-full bg-slate-200"
      >
        <div
          className={`h-full rounded-full ${
            coverage === 1
              ? "bg-slate-700"
              : "bg-amber-500"
          }`}
          style={{
            width: `${percentage}%`,
          }}
        />
      </div>

      <p className="mt-3 text-xs leading-5 text-slate-500">
        Coverage measures the share of configured risk
        rules that could be assessed, not the share of
        all possible legal risks.
      </p>
    </div>
  );
}

function RiskAssessment({ summary, verified }) {
  const risk = verified
    ? summary.risk
    : null;

  const presentation =
    getRiskPresentation(summary);

  return (
    <div className="space-y-5">
      <SectionHeading
        icon={ShieldAlert}
        title="Contract risk assessment"
        description="Recorded risk classification, assessment coverage and evidence-supported risk findings."
      />

      <Notice
        title={presentation.label}
        tone={presentation.tone}
      >
        {riskDescription(summary)}
      </Notice>

      {risk && (
        <>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Metric
              label="Recorded risk level"
              value={humanize(risk.level)}
              description={
                risk.complete
                  ? "Configured rule classification"
                  : "Minimum recorded classification"
              }
            />

            <Metric
              label="Recorded risk points"
              value={formatNumber(
                risk.total_points
              )}
            />

            <Metric
              label="Rule coverage"
              value={formatCoverage(
                risk.coverage
              )}
              tone={
                risk.complete
                  ? "neutral"
                  : "warning"
              }
            />

            <Metric
              label="Assessment completeness"
              value={
                risk.complete
                  ? "Complete"
                  : "Incomplete"
              }
              tone={
                risk.complete
                  ? "neutral"
                  : "warning"
              }
            />
          </div>

          <CoverageIndicator
            coverage={risk.coverage}
          />

          {asArray(risk.rule_outcomes).length > 0 && (
            <section className="space-y-3">
              <h4 className="font-bold">What we checked in your contract</h4>
              <p className="text-sm text-slate-600">
                Each check explains what we found. If information is missing or needs review, we cannot confirm the result.
              </p>
              <DataTable
                caption="Contract risk checks and results"
                headers={["What we checked", "Result", "Risk points", "What this means"]}
                rows={asArray(risk.rule_outcomes).map((item) => [
                  <span key="rule" className="font-medium">{riskTitle(item.rule_name)}</span>,
                  <span key="outcome" className={
                    item.outcome === "triggered" ? "font-semibold text-red-700" :
                    ["unassessed", "needs_review"].includes(item.outcome) ? "font-semibold text-amber-800" :
                    "font-medium text-slate-700"
                  }>{riskOutcome(item.outcome)}</span>,
                  formatNumber(item.points),
                  <div key="reason" className="space-y-2">
                    <p>{riskReason(item.reason)}</p>
                    <EvidenceReferences citations={asArray(item.citations)} />
                  </div>,
                ])}
              />
            </section>
          )}

          {risk.note && (
            <TextBlock title="Assessment scope">
              {risk.note}
            </TextBlock>
          )}

          <section>
            <h4 className="mb-3 font-bold">
              Recorded risk findings
            </h4>

            <EvidenceList
              lines={asArray(risk.lines).map(line => ({ ...line, text: readerRiskLine(line.text) }))}
              tone="danger"
              emptyMessage={
                "No triggered risk findings are present in the released summary. " +
                "This does not establish that the contract is risk-free."
              }
            />
          </section>
        </>
      )}

      {verified &&
        asArray(summary.suggestions).length > 0 && (
          <section className="space-y-3">
            <h4 className="font-bold">
              Additional potential risks
            </h4>

            <Notice title="Advisory observations">
              These observations require further investigation.
              They are not confirmed risk findings and are
              not included in the recorded rule-based score.
            </Notice>

            <EvidenceList
              lines={summary.suggestions}
              tone="warning"
            />
          </section>
        )}
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Compliance assessment                                                      */
/* -------------------------------------------------------------------------- */

function ComplianceAssessment({
  summary,
  verified,
}) {
  const groups = groupCompliance(
    verified ? summary.compliance : []
  );

  const total =
    groups.met.length +
    groups.unmet.length +
    groups.other.length;

  return (
    <div className="space-y-5">
      <SectionHeading
        icon={ShieldCheck}
        title="Compliance assessment"
        description="Released policy-check conclusions, identified exceptions and recorded corrective actions."
      />

      <TextBlock title="Assessment conclusion">
        {complianceDescription(summary)}
      </TextBlock>

      {verified && total > 0 && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Metric
              label="Policy checks met"
              value={groups.met.length}
              tone="success"
            />

            <Metric
              label="Policy checks not met"
              value={groups.unmet.length}
              tone={
                groups.unmet.length
                  ? "danger"
                  : "neutral"
              }
            />

            <Metric
              label="Other observations"
              value={groups.other.length}
            />
          </div>

          {groups.unmet.length > 0 && (
            <section>
              <h4 className="mb-3 flex items-center gap-2 font-bold">
                <XCircle className="h-4 w-4 text-red-600" />
                Policy exceptions and corrective actions
              </h4>

              <EvidenceList
                lines={groups.unmet}
                tone="danger"
              />
            </section>
          )}

          {groups.met.length > 0 && (
            <section>
              <h4 className="mb-3 flex items-center gap-2 font-bold">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                Requirements recorded as met
              </h4>

              <EvidenceList
                lines={groups.met}
                tone="success"
              />
            </section>
          )}

          {groups.other.length > 0 && (
            <section>
              <h4 className="mb-3 font-bold">
                Additional observations
              </h4>

              <EvidenceList
                lines={groups.other}
              />
            </section>
          )}
        </>
      )}

      <Notice title="Compliance scope">
        The absence of a non-compliant finding is not proof
        of legal compliance. Unresolved requirements may
        require targeted document review and independent
        legal assessment.
      </Notice>
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Verification                                                               */
/* -------------------------------------------------------------------------- */

function VerificationSection({
  summary,
  verification,
}) {
  const gaps = uniqueStrings(
    asArray(summary.could_not_confirm).map(readerRiskGap)
  );

  const issueCodes = uniqueStrings(
    verification?.issue_codes
  );

  return (
    <div className="space-y-5">
      <SectionHeading
        icon={Fingerprint}
        title="Evidence verification"
        description="Verification outcomes, withheld findings and information requiring further confirmation."
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <Metric
          label="Verification result"
          value={humanize(
            summary.verification_result
          )}
          tone={
            summary.verification_result === "fail"
              ? "danger"
              : summary.verification_result === "pass"
                ? "success"
                : "warning"
          }
        />

        <Metric
          label="Semantic verification"
          value={
            verification
              ? verification.semantic_checked
                ? "Performed"
                : "Not performed"
              : "Unavailable"
          }
        />

        <Metric
          label="Withheld findings"
          value={formatNumber(
            verification?.withheld_count
          )}
          tone={
            verification?.withheld_count > 0
              ? "warning"
              : "neutral"
          }
        />
      </div>

      {verification ? (
        <>
          {Object.keys(
            verification.counts || {}
          ).length > 0 && (
            <DataTable
              caption="Verification outcome counts"
              headers={[
                "Verification outcome",
                "Recorded count",
              ]}
              rows={Object.entries(
                verification.counts
              ).map(([key, count]) => [
                humanize(key),
                formatNumber(count),
              ])}
            />
          )}

          {!verification.semantic_checked && (
            <Notice title="Semantic verification limitation">
              Semantic verification was not performed.
              Evidence matching alone does not independently
              establish that a legal interpretation is correct.
            </Notice>
          )}

          {issueCodes.length > 0 && (
            <section className="rounded-xl border border-slate-200 p-5">
              <h4 className="font-bold">
                Recorded verification issue categories
              </h4>

              <ul className="mt-3 space-y-2">
                {issueCodes.map((code) => (
                  <li
                    key={code}
                    className="flex items-start gap-2 text-sm leading-6 text-slate-600"
                  >
                    <AlertCircle className="mt-1 h-4 w-4 shrink-0 text-amber-600" />
                    {humanize(code)}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      ) : (
        <EmptyState message="Detailed verification metadata is unavailable." />
      )}

      <section>
        <h4 className="mb-3 font-bold">
          Items requiring further confirmation
        </h4>

        {gaps.length ? (
          <div className="space-y-3">
            {gaps.map((gap) => (
              <div
                key={gap}
                className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-4"
              >
                <AlertCircle className="mt-1 h-4 w-4 shrink-0 text-amber-600" />

                <p className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-700">
                  {gap}
                </p>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message="No additional unresolved items were recorded." />
        )}
      </section>

      <Notice
        title="Evidence release policy"
        tone="info"
      >
        Withheld substantive findings are not reproduced.
        Review unresolved items against the original contract
        before relying on the assessment.
      </Notice>
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Recommendations and statutory references                                   */
/* -------------------------------------------------------------------------- */

function LegalReferences({ references }) {
  const grouped = groupReferences(references);

  return (
    <section className="space-y-4">
      <SectionHeading
        icon={BookOpen}
        title="Legal and statutory references"
        description="Sources retrieved during legal research. Retrieval does not establish statutory applicability to every contract finding."
      />

      {!grouped.length ? (
        <EmptyState message="No statutory references were recorded." />
      ) : (
        grouped.map((reference) => {
          const url = safeReferenceUrl(
            reference.url
          );

          return (
            <article
              key={JSON.stringify([
                reference.title,
                reference.url,
              ])}
              className="rounded-xl border border-slate-200 bg-white p-4"
            >
              <div className="flex items-start gap-3">
                <Scale className="mt-1 h-5 w-5 shrink-0 text-slate-500" />

                <div className="min-w-0 flex-1">
                  <h4 className="break-words text-sm font-bold">
                    {reference.title}
                  </h4>

                  {reference.pages.length > 0 && (
                    <p className="mt-2 text-xs leading-5 text-slate-500">
                      Retrieved source pages:{" "}
                      {reference.pages.join(", ")}
                    </p>
                  )}

                  {url && (
                    <a
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-3 inline-flex items-center gap-2 text-sm font-semibold text-orange-700 underline-offset-4 hover:underline"
                    >
                      Open reference source
                      <ArrowRight className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              </div>
            </article>
          );
        })
      )}
    </section>
  );
}

function RecommendationsSection({
  result,
  orchestration,
}) {
  const recommendations =
    getRecommendations(result);

  return (
    <div className="space-y-8">
      <section>
        <SectionHeading
          icon={ListChecks}
          title="Recommendations and next actions"
          description="Actions recorded by the released analysis and review workflow."
        />

        {recommendations.length ? (
          <div className="space-y-3">
            {recommendations.map(
              (recommendation, index) => (
                <article
                  key={recommendation.text}
                  className="flex items-start gap-4 rounded-xl border border-slate-200 bg-white p-4"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-sm font-bold text-slate-700">
                    {String(index + 1).padStart(2, "0")}
                  </span>

                  <div className="min-w-0 flex-1">
                    <p className="whitespace-pre-wrap break-words text-sm leading-7 text-slate-700">
                      {recommendation.text}
                    </p>

                    <p className="mt-2 text-xs font-semibold text-slate-500">
                      {recommendation.source === "review"
                        ? "Review-related action"
                        : "Finding-related action"}
                    </p>
                  </div>
                </article>
              )
            )}
          </div>
        ) : (
          <EmptyState message="No additional recommendations were recorded." />
        )}
      </section>

      <LegalReferences
        references={
          orchestration?.legal_references
        }
      />
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Governance and technical metadata                                          */
/* -------------------------------------------------------------------------- */

function TechnicalSection({
  result,
  summary,
  orchestration,
}) {
  return (
    <div className="space-y-6">
      <SectionHeading
        icon={Activity}
        title="Analysis details"
        description="Human-review governance, recorded execution metrics and multi-agent orchestration."
      />

      <section className="space-y-3">
        <h4 className="flex items-center gap-2 font-bold">
          <ClipboardCheck className="h-5 w-5 text-slate-600" />
          Human review and governance
        </h4>

        <DataTable
          caption="Report governance"
          headers={["Measure", "Recorded status"]}
          rows={[
            [
              "Release status",
              humanize(result.status),
            ],
            [
              "Human review",
              result.reviewed
                ? "Completed"
                : "Not performed",
            ],
            [
              "Overview source",
              humanize(summary.overview_source),
            ],
            [
              "Review required",
              orchestration
                ? orchestration.needs_human_review
                  ? "Yes"
                  : "No"
                : "Unavailable",
            ],
          ]}
        />

        {result.reviewer_note && (
          <TextBlock title="Reviewer comments">
            {result.reviewer_note}
          </TextBlock>
        )}

        {result.reviewed && (
          <p className="text-xs leading-6 text-slate-500">
            Human review indicates completion of the
            configured release process. It is not a
            certification that every legal issue has
            been resolved.
          </p>
        )}
      </section>

      {orchestration ? (
        <>
          <section>
            <h4 className="mb-3 font-bold">
              Execution metrics
            </h4>

            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Metric
                label="Analysis duration"
                value={formatDuration(
                  orchestration.duration_ms
                )}
              />

              <Metric
                label="Model calls"
                value={formatNumber(
                  orchestration.total_llm_calls
                )}
              />

              <Metric
                label="Total tokens"
                value={formatNumber(
                  orchestration.total_tokens
                )}
              />

              <Metric
                label="Estimated model cost"
                value={formatCost(
                  orchestration.estimated_cost_usd
                )}
              />
            </div>

            <p className="mt-3 text-xs leading-6 text-slate-500">
              Model cost is estimated and may differ from
              actual provider billing. Execution metrics
              do not establish legal accuracy.
            </p>
          </section>

          <DataTable
            caption="Guardrail intervention counts"
            headers={[
              "Safety measure",
              "Recorded count",
            ]}
            rows={[
              [
                "Guardrail blocks",
                formatNumber(
                  orchestration.guardrail_blocks
                ),
              ],
              [
                "Guardrail flags",
                formatNumber(
                  orchestration.guardrail_flags
                ),
              ],
            ]}
          />

          {asArray(
            orchestration.review_codes
          ).length > 0 && (
            <section className="rounded-xl border border-slate-200 p-4">
              <h4 className="text-sm font-bold">
                Review trigger categories
              </h4>

              <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-600">
                {uniqueStrings(
                  orchestration.review_codes
                ).map((code) => (
                  <li key={code}>
                    {humanize(code)}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {asArray(orchestration.steps).length > 0 && (
            <section>
              <h4 className="mb-3 font-bold">
                Agent execution records
              </h4>

              <DataTable
                caption="Agent execution metrics"
                headers={[
                  "Agent",
                  "Status",
                  "Duration",
                  "Calls",
                  "Tokens",
                ]}
                rows={orchestration.steps.map(
                  (step) => [
                    humanize(step.agent),
                    humanize(step.status),
                    formatDuration(step.duration_ms),
                    formatNumber(step.llm_calls),
                    formatNumber(step.tokens),
                  ]
                )}
              />

              <p className="mt-3 text-xs leading-6 text-slate-500">
                Agent durations may overlap because workflow
                stages can execute concurrently.
              </p>
            </section>
          )}

          <OrchestrationPipeline
            orchestration={orchestration}
          />
        </>
      ) : (
        <EmptyState message="Orchestration metadata is unavailable." />
      )}
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Accessible report navigation                                               */
/* -------------------------------------------------------------------------- */

function ReportNavigation({
  tab,
  setTab,
  baseId,
}) {
  const buttons = useRef({});

  function handleKeyDown(event, currentId) {
    const index = TABS.findIndex(
      (item) => item.id === currentId
    );

    let nextIndex;

    switch (event.key) {
      case "ArrowRight":
        nextIndex = (index + 1) % TABS.length;
        break;

      case "ArrowLeft":
        nextIndex =
          (index - 1 + TABS.length) %
          TABS.length;
        break;

      case "Home":
        nextIndex = 0;
        break;

      case "End":
        nextIndex = TABS.length - 1;
        break;

      default:
        return;
    }

    event.preventDefault();

    const nextId = TABS[nextIndex].id;

    setTab(nextId);
    buttons.current[nextId]?.focus();
  }

  return (
    <nav
      role="tablist"
      aria-label="Contract report sections"
      aria-orientation="horizontal"
      className="flex gap-2 overflow-x-auto border-b border-slate-200 pb-3"
    >
      {TABS.map(({ id, label, icon: Icon }) => {
        const selected = tab === id;

        return (
          <button
            key={id}
            ref={(element) => {
              buttons.current[id] = element;
            }}
            id={`${baseId}-tab-${id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${baseId}-panel-${id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => setTab(id)}
            onKeyDown={(event) =>
              handleKeyDown(event, id)
            }
            className={`inline-flex shrink-0 items-center gap-2 rounded-lg px-3.5 py-3 text-xs font-bold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-500 ${
              selected
                ? "bg-zinc-950 text-white"
                : "bg-slate-50 text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Icon
              aria-hidden="true"
              className={`h-4 w-4 ${
                selected
                  ? "text-[#b8ff5d]"
                  : "text-slate-500"
              }`}
            />

            {label}
          </button>
        );
      })}
    </nav>
  );
}


/* -------------------------------------------------------------------------- */
/* Released report workspace                                                  */
/* -------------------------------------------------------------------------- */

function ReleasedReport({
  jobId,
  result,
  detailError,
  onRefresh,
}) {
  const baseId = useId();

  const [tab, setTab] = useState("overview");
  const [downloadFormat, setDownloadFormat] =
    useState(null);

  const [downloadError, setDownloadError] =
    useState("");

  const mountedRef = useRef(false);
  const downloadLock = useRef(false);

  const summary = result.summary;
  const orchestration = result.orchestration;
  const verification = orchestration?.verification;

  const verified = isVerifiedSummary(summary);

  const riskPresentation =
    getRiskPresentation(summary);

  const risk = verified
    ? summary.risk
    : null;

  const warnings = uniqueStrings(
    result.warnings
  );

  const factsCount = verified
    ? normalizeLines(summary.key_facts).length
    : 0;

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
    };
  }, []);

  async function handleDownload(format) {
    if (downloadLock.current) return;

    if (
      result.status !== "released" ||
      result.job_id !== jobId
    ) {
      return;
    }

    downloadLock.current = true;

    setDownloadFormat(format);
    setDownloadError("");

    try {
      if (format === "pdf") {
        await downloadReportPdf(jobId);
      } else if (format === "markdown") {
        await downloadReportMarkdown(jobId);
      }
    } catch (error) {
      if (mountedRef.current) {
        setDownloadError(
          cleanText(error?.message) ||
          "Report download failed. Please try again."
        );
      }
    } finally {
      downloadLock.current = false;

      if (mountedRef.current) {
        setDownloadFormat(null);
      }
    }
  }

  const panels = {
    overview: () => (
      <ExecutiveOverview
        summary={summary}
        verification={verification}
        verified={verified}
      />
    ),

    facts: () => (
      <ContractFacts
        summary={summary}
        verified={verified}
      />
    ),

    risks: () => (
      <RiskAssessment
        summary={summary}
        verified={verified}
      />
    ),

    compliance: () => (
      <ComplianceAssessment
        summary={summary}
        verified={verified}
      />
    ),

    evidence: () => (
      <VerificationSection
        summary={summary}
        verification={verification}
      />
    ),

    recommendations: () => (
      <RecommendationsSection
        result={result}
        orchestration={orchestration}
      />
    ),

    technical: () => (
      <TechnicalSection
        result={result}
        summary={summary}
        orchestration={orchestration}
      />
    ),
  };

  return (
    <div className="lm-card overflow-hidden">
      {/* Report identity and export actions */}

      <header className="border-b border-slate-200 bg-white p-5 sm:p-7">
        <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
          <div className="min-w-0">
            <p className="lm-eyebrow">
              Legal intelligence workspace
            </p>

            <h2 className="mt-2 text-2xl font-black tracking-tight text-zinc-950 sm:text-3xl">
              Contract analysis report
            </h2>

            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
              Evidence-based contract assessment,
              legal findings and review information.
            </p>

            <p className="mt-3 break-all font-mono text-[11px] text-slate-400">
              Report ID: {jobId}
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={Boolean(downloadFormat)}
              onClick={() =>
                handleDownload("markdown")
              }
              className="lm-btn-secondary"
            >
              {downloadFormat === "markdown" ? (
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
              ) : (
                <FileText className="h-4 w-4" />
              )}

              {downloadFormat === "markdown"
                ? "Exporting..."
                : "Markdown"}
            </button>

            <button
              type="button"
              disabled={Boolean(downloadFormat)}
              onClick={() =>
                handleDownload("pdf")
              }
              className="lm-btn-primary"
            >
              {downloadFormat === "pdf" ? (
                <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
              ) : (
                <FileDown className="h-4 w-4" />
              )}

              {downloadFormat === "pdf"
                ? "Preparing PDF..."
                : "Download PDF"}
            </button>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-slate-100 pt-4">
          <span className="inline-flex items-center gap-2 text-xs font-bold text-emerald-700">
            <CheckCircle2 className="h-4 w-4" />
            Report released
          </span>

          <span className="inline-flex items-center gap-2 text-xs font-semibold text-slate-600">
            <ShieldCheck className="h-4 w-4" />

            {result.reviewed
              ? "Human reviewed"
              : "Released without human review"}
          </span>

          <span className="inline-flex items-center gap-2 text-xs font-semibold text-slate-600">
            <ClipboardCheck className="h-4 w-4" />
            {humanize(summary.status)}
          </span>
        </div>
      </header>

      <div className="space-y-6 p-5 sm:p-7">
        {/* Release and export messages */}

        {downloadError && (
          <div role="alert">
            <Notice
              title="Export failed"
              tone="danger"
            >
              {downloadError}
            </Notice>
          </div>
        )}

        {result.notice && (
          <Notice tone="info">
            {result.notice}
          </Notice>
        )}

        {detailError && (
          <div role="status">
            <Notice title="Supplementary data unavailable">
              Some additional assessment details could not
              be retrieved. The report below uses the
              released summary.

              {onRefresh && (
                <button
                  type="button"
                  onClick={onRefresh}
                  className="ml-2 font-bold underline"
                >
                  Retry
                </button>
              )}
            </Notice>
          </div>
        )}

        {/* Material assessment limitations */}

        {!verified && (
          <Notice
            title="Verification limitation"
            tone="danger"
          >
            The analysis did not pass verification.
            Substantive contract findings are suppressed.
            Release status does not establish analytical
            accuracy.
          </Notice>
        )}

        {verified && risk && !risk.complete && (
          <Notice title="Incomplete risk assessment">
            {riskDescription(summary)}
          </Notice>
        )}

        {/* Executive assessment metrics */}

        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Metric
            label="Risk classification"
            value={riskPresentation.label}
            tone={riskPresentation.tone}
            description="Configured risk rules"
          />

          <Metric
            label="Risk rule coverage"
            value={formatCoverage(risk?.coverage)}
            tone={
              risk && !risk.complete
                ? "warning"
                : "neutral"
            }
          />

          <Metric
            label="Verification result"
            value={humanize(
              summary.verification_result
            )}
            tone={
              summary.verification_result === "fail"
                ? "danger"
                : summary.verification_result === "pass"
                  ? "success"
                  : "warning"
            }
          />

          <Metric
            label="Released contract facts"
            value={formatNumber(factsCount)}
            description="Distinct summary entries"
          />
        </div>

        {/* Report navigation */}

        <ReportNavigation
          tab={tab}
          setTab={setTab}
          baseId={baseId}
        />

        {/* Active report section */}

        {TABS.map(({ id }) => (
          <div
            key={id}
            id={`${baseId}-panel-${id}`}
            role="tabpanel"
            aria-labelledby={`${baseId}-tab-${id}`}
            hidden={tab !== id}
            tabIndex={tab === id ? 0 : -1}
            className="min-w-0 focus-visible:outline focus-visible:outline-2 focus-visible:outline-orange-500"
          >
            {tab === id ? panels[id]() : null}
          </div>
        ))}

        {/* Global limitations */}

        {warnings.length > 0 && (
          <section className="rounded-xl border border-amber-200 bg-amber-50 p-5">
            <h3 className="flex items-center gap-2 text-sm font-bold text-amber-900">
              <AlertCircle className="h-4 w-4" />
              Analysis limitations
            </h3>

            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-amber-900">
              {warnings.map((warning) => (
                <li
                  key={warning}
                  className="break-words"
                >
                  {warning}
                </li>
              ))}
            </ul>
          </section>
        )}

        <footer className="border-t border-slate-200 pt-5">
          <h4 className="text-xs font-bold text-slate-600">
            Assessment scope and disclaimer
          </h4>

          {summary.disclaimer && (
            <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-6 text-slate-500">
              {summary.disclaimer}
            </p>
          )}

          <p className="mt-2 text-xs leading-6 text-slate-500">
            {DISCLAIMER}
          </p>
        </footer>
      </div>
    </div>
  );
}


/* -------------------------------------------------------------------------- */
/* Public component                                                           */
/* -------------------------------------------------------------------------- */

export default function ContractAnalysisReport({
  jobId,
  result,
  error,
  detailError,
  onRefresh,
  isAdmin = false,
}) {
  /*
   * The component intentionally does not render raw
   * risks or compliance props.
   *
   * Existing callers may continue passing those props.
   * Substantive report content is derived exclusively
   * from the released summary.
   *
   * Server-side authorization remains authoritative.
   */

  const released = Boolean(
    !error &&
    result?.status === "released" &&
    result?.workflow === "full_analysis" &&
    result?.job_id === jobId &&
    result?.summary
  );

  if (!released) {
    return (
      <section className="lm-card overflow-hidden">
        <header className="border-b border-slate-200 p-5 sm:p-7">
          <p className="lm-eyebrow">
            Legal intelligence workspace
          </p>

          <h2 className="mt-2 text-2xl font-black tracking-tight">
            Contract analysis report
          </h2>

          <p className="mt-2 break-all font-mono text-[11px] text-slate-500">
            Report ID: {jobId}
          </p>
        </header>

        <div className="space-y-4 p-5 sm:p-7">
          {!error && (!result || result.status !== "released") && (
            <LiveAgentPipeline result={result} />
          )}
          <StatusPanel
            result={result}
            error={error}
            onRefresh={onRefresh}
            isAdmin={isAdmin}
          />
        </div>
      </section>
    );
  }

  return (
    <section className="min-w-0">
      <ReleasedReport
        key={jobId}
        jobId={jobId}
        result={result}
        detailError={detailError}
        onRefresh={onRefresh}
      />
    </section>
  );
}
