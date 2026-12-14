import { test } from "node:test";
import assert from "node:assert/strict";
import { TIME_RANGES, timeRangeBounds, sameTimeWindow, inTimeWindow } from "../src/utils/timeRange.js";

test("all ranges share the same half-open UTC contract", () => {
  const now = new Date("2026-12-14T06:00:00.000Z");
  for (const { value, minutes } of TIME_RANGES) {
    const bounds = timeRangeBounds(value, now);
    assert.equal(Date.parse(bounds.end) - Date.parse(bounds.start), minutes * 60000);
    assert.equal(inTimeWindow(bounds.start, bounds), true);
    assert.equal(inTimeWindow(bounds.end, bounds), false);
    assert.equal(inTimeWindow(new Date(Date.parse(bounds.start)-1).toISOString(), bounds), false);
    assert.equal(sameTimeWindow({ window_start: bounds.start, window_end: bounds.end }, bounds), true);
    assert.equal(sameTimeWindow({ window_start: bounds.start, window_end: new Date(now.getTime()+1).toISOString() }, bounds), false);
  }
});
