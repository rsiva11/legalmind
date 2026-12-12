import { test } from "node:test";
import assert from "node:assert/strict";
import { TIME_RANGES, timeRangeBounds } from "../src/utils/timeRange.js";

test("all supported relative ranges use exact UTC boundaries", () => {
  const now = new Date("2026-12-12T11:05:00.000Z");
  assert.equal(TIME_RANGES.length, 8);
  for (const { value, minutes } of TIME_RANGES) {
    const { start, end } = timeRangeBounds(value, now);
    assert.equal(end, now.toISOString());
    assert.equal(Date.parse(end) - Date.parse(start), minutes * 60000);
  }
  assert.throws(() => timeRangeBounds("unknown", now));
});
