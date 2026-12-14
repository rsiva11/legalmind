export const TIME_RANGES = Object.freeze([
  { value: "5m", label: "Last 5 min", minutes: 5 },
  { value: "15m", label: "Last 15 min", minutes: 15 },
  { value: "1h", label: "Last 1 hour", minutes: 60 },
  { value: "6h", label: "Last 6 hours", minutes: 360 },
  { value: "24h", label: "Last day", minutes: 1440 },
  { value: "7d", label: "Last week", minutes: 10080 },
  { value: "30d", label: "Last month", minutes: 43200 },
  { value: "60d", label: "Last 60 days", minutes: 86400 },
].map(Object.freeze));

export const DEFAULT_TIME_RANGE = "24h";

export function timeRangeBounds(value, now = new Date()) {
  const range = TIME_RANGES.find(item => item.value === value);
  if (!range || !Number.isFinite(now.getTime())) throw new Error("Invalid time range.");
  return { start: new Date(now.getTime() - range.minutes * 60000).toISOString(), end: now.toISOString() };
}

export function timeRangeParams(value, now) {
  return new URLSearchParams(timeRangeBounds(value, now));
}

export function sameTimeWindow(response, bounds) {
  if (!response || !bounds) return false;
  const start = Date.parse(response.window_start);
  const end = Date.parse(response.window_end);
  return Number.isFinite(start) && Number.isFinite(end) &&
    start === Date.parse(bounds.start) && end === Date.parse(bounds.end);
}

export function inTimeWindow(value, bounds) {
  const at = Date.parse(value);
  return Number.isFinite(at) && Boolean(bounds) &&
    at >= Date.parse(bounds.start) && at < Date.parse(bounds.end);
}

export function windowLabel(bounds) {
  if (!bounds) return "";
  return `${new Date(bounds.start).toLocaleString()} – ${new Date(bounds.end).toLocaleString()}`;
}
