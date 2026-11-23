import test from 'node:test';
import assert from 'node:assert/strict';
import { calendarBars } from '../lib/aggregate.ts';
import { rangeStart, parseSession, sessionQuery } from '../lib/market.ts';
import { zoomView, fitView } from '../modules/workbench/viewport.ts';

test('history ranges survive URL navigation, leap years and month ends', () => {
  assert.equal(rangeStart('2024-02-29', '1Y'), '2023-02-28');
  assert.equal(rangeStart('2024-03-31', '1M'), '2024-02-29');
  const session = {
    date: '2024-04-05',
    symbol: 'SPY',
    time: '09:30',
    interval: '1w',
    from: '2023-04-05',
  };
  assert.deepEqual(parseSession(new URLSearchParams(sessionQuery(session))), session);
  assert.equal(
    parseSession(new URLSearchParams(sessionQuery({ ...session, from: '2025-01-01' }))),
    null,
  );
  assert.equal(sessionQuery({ ...session, from: undefined }).includes('from'), false);
});
test('calendar candles retain OHLC, volume and the last included trading day across weeks and months', () => {
  const rows = ['2024-03-28', '2024-04-01', '2024-04-02'].map((date, i) => ({
    t: Date.parse(date + 'T14:00Z'),
    open: 10 + i,
    high: 15 + i,
    low: 8 - i,
    close: 12 + i,
    volume: i + 1,
    partial: i === 2,
  }));
  for (const interval of ['1w', '1M'])
    assert.deepEqual(calendarBars(rows, interval), [
      { ...rows[0], endT: rows[0].t },
      { ...rows[1], high: 17, low: 6, close: 14, volume: 5, partial: true, endT: rows[2].t },
    ]);
});
test('anchored zoom and pan stay inside available bars', () => {
  const all = { start: 0, count: 100 };
  assert.deepEqual(zoomView(100, all, 0.5, 1), { start: 50, count: 50 });
  assert.deepEqual(zoomView(100, { start: 80, count: 20 }, 10, 1), all);
  assert.deepEqual(fitView(100, 20, -9), { start: 0, count: 20 });
});
