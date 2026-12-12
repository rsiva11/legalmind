import { Clock3 } from "lucide-react";
import { TIME_RANGES } from "../utils/timeRange";

export default function TimeRangeFilter({ value, onChange, disabled = false }) {
  return (
    <label className="inline-flex min-w-0 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700">
      <Clock3 className="h-4 w-4 shrink-0" aria-hidden="true" />
      <span className="sr-only">Time range</span>
      <select className="min-h-8 min-w-0 bg-transparent" value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
        {TIME_RANGES.map(({ value: key, label }) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
  );
}
