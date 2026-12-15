import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TIME_RANGES, DEFAULT_TIME_RANGE, timeRangeBounds, timeRangeParams, sameTimeWindow, inTimeWindow } from '../src/utils/timeRange.js';
const now = new Date('2026-12-14T11:05:00.000Z');
test('all eight release time filters have the intended durations', () => {
  const expected = { '5m':5, '15m':15, '1h':60, '6h':360, '24h':1440, '7d':10080, '30d':43200, '60d':86400 };
  assert.deepEqual(Object.fromEntries(TIME_RANGES.map(r=>[r.value,r.minutes])), expected);
  assert.equal(DEFAULT_TIME_RANGE, '24h');
  for (const [value,minutes] of Object.entries(expected)) {
    const {start,end} = timeRangeBounds(value,now);
    assert.equal(end,now.toISOString());
    assert.equal(Date.parse(end)-Date.parse(start),minutes*60000);
    assert.deepEqual(Object.fromEntries(timeRangeParams(value,now)), {start,end});
  }
});
test('invalid range and invalid date are rejected', () => {
  assert.throws(()=>timeRangeBounds('unknown',now));
  assert.throws(()=>timeRangeBounds('5m',new Date(NaN)));
});

test("date boundaries are inclusive at start and exclusive at end", () => {
  const bounds = timeRangeBounds("5m", now);
  assert.equal(inTimeWindow(bounds.start, bounds), true);
  assert.equal(inTimeWindow(bounds.end, bounds), false);
  assert.equal(inTimeWindow("invalid", bounds), false);
  assert.equal(sameTimeWindow({window_start: bounds.start, window_end: bounds.end}, bounds), true);
  assert.equal(sameTimeWindow({window_start: bounds.start, window_end: new Date(Date.parse(bounds.end) + 1000).toISOString()}, bounds), false);
});
