// Presentation only: internal rule IDs and governed outcomes remain intact.
const TITLES = Object.freeze({
  "short non-renewal notice": "Notice needed to prevent automatic renewal",
  "long payment period": "Time allowed for payment",
  "governing law outside approved jurisdictions": "Law that governs the contract",
  "long initial term": "Length of the initial contract",
  "very long termination notice (lock-in)": "Notice needed to end the contract",
});
const OUTCOMES = Object.freeze({
  triggered: "Risk identified",
  not_triggered: "No issue found in this check",
  unassessed: "Not enough information",
  needs_review: "Needs review",
  not_applicable: "Does not apply",
});
const REASONS = Object.freeze({
  "Excluded by an explicitly configured, evidence-supported applicability condition.":
    "The contract evidence shows that this check does not apply.",
  "Required contractual information was not established in available evidence.":
    "The available contract evidence does not confirm the information needed for this check.",
  "Required evidence is missing, withheld or not sufficiently verified; review the original contract.":
    "We could not verify the information needed for this check. Review the original contract.",
});
function lookup(dictionary, key, fallback) {
  return Object.prototype.hasOwnProperty.call(dictionary, key) ? dictionary[key] : fallback;
}
export function riskTitle(name) {
  const value = typeof name === "string"
    ? name.trim().replace(/^RK-\d+\s*[\u2013\u2014:-]\s*/i, "").trim()
    : "";
  return lookup(TITLES, value.toLowerCase(), value || "Contract risk check");
}
export function riskOutcome(value) {
  return lookup(OUTCOMES, value, "Outcome unavailable");
}
export function riskReason(value) {
  const text = typeof value === "string" ? value.trim() : "";
  return lookup(REASONS, text, text || "No explanation is available for this check.");
}
export function readerRiskGap(value) {
  if (typeof value !== "string") return value;
  const match = value.match(/^Risk rule RK-\d+\s*\((.+)\):\s*([\s\S]*)$/i)
    || value.match(/^Risk check:\s*(.+?)\s*[\u2013\u2014]\s*([\s\S]*)$/i);
  return match ? `Risk check: ${riskTitle(match[1])} — ${riskReason(match[2])}` : value;
}
export function readerRiskLine(value) {
  if (typeof value !== "string") return value;
  const match = value.match(/^(HIGH|MEDIUM|LOW|CRITICAL) risk: (.+?)\. /i);
  if (!match || !Object.prototype.hasOwnProperty.call(TITLES, match[2].toLowerCase())) return value;
  const severity = match[1][0].toUpperCase() + match[1].slice(1).toLowerCase();
  return `${severity} risk: ${riskTitle(match[2])}. ${value.slice(match[0].length)}`;
}
