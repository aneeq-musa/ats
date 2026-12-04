import test from 'node:test';
import assert from 'node:assert/strict';
import { aggregateSessions, calendarBars } from '../lib/aggregate.ts';
import { rangeStart, parseSession, sessionQuery } from '../lib/market.ts';
import { olderWindow, prependBars, tickWindowAt } from '../lib/chart-history.ts';
import { chartTimeline, chartTime, tradeLevels } from '../components/charts/chart-data.ts';
import { zoomView, fitView, visibleView } from '../components/charts/viewport.ts';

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
  assert.deepEqual(visibleView([{ t: 1 }, { t: 2 }, { t: 3 }], { anchor: 3, start: 0, count: 1 }), {
    start: 2, count: 1,
  });
});

test('the chart inserts whitespace for intraday gaps and keeps session boundaries distinct', () => {
  const start = Date.parse('2024-04-01T13:30Z');
  const times = [start, start + 120_000, start + 86_400_000];
  const bars = times.map((t) => ({ t, open: 20, high: 21, low: 19, close: 20, volume: 1, partial: false }));
  const timeline = chartTimeline(bars, '1m');
  assert.deepEqual(timeline.times, [start, start + 60_000, ...times.slice(1)].map(chartTime));
  assert.equal(timeline.indexByTime.has(chartTime(start + 60_000)), false);
  assert.equal(timeline.indexByTime.get(chartTime(times[1])), 1);
  assert.deepEqual(timeline.boundaries, [{ t: times[2] }]);
  assert.deepEqual(chartTimeline(bars, '1d').times, times.map(chartTime));
  const trade = { id: '1', side: 1, entry: { t: start, price: 20 }, exit: { t: start, price: 21 } };
  const levels = tradeLevels(trade, bars, '1m', true);
  assert.deepEqual(levels.map(({ label, price, to }) => [label, price, to]), [
    ['Entry', 20, times[1]], ['Exit', 21, times[1]],
  ]);
});

test('scroll history uses adjacent half-open pages aligned to weekly and monthly candles', () => {
  const session = { symbol: 'AAPL', date: '2025-04-01', time: '09:30', interval: '1w' };
  const weekly = olderWindow(session, '2025-03-31');
  assert.deepEqual(weekly, { start: '2022-04-04', end: '2025-03-31', next: '2022-04-04' });
  assert.equal(olderWindow(session, '2025-04-01'), null);
  assert.deepEqual(olderWindow({ ...session, interval: '1M' }, '2025-04-01'), {
    start: '2022-04-01', end: '2025-04-01', next: '2022-04-01',
  });
  assert.deepEqual(olderWindow({ ...session, interval: '1d' }, '2016-01-04'), {
    start: '2016-01-01', end: '2016-01-04', next: undefined,
  });
  const latest = { t: 3, close: 10 };
  assert.deepEqual(prependBars([latest], [{ t: 1 }, { t: 2 }, { t: 3, close: 9 }]), [
    { t: 1 }, { t: 2 }, latest,
  ]);
});

test('intraday pages align candles separately on both sides of daylight saving time', () => {
  const times = ['2025-03-07T14:30Z', '2025-03-07T14:31Z', '2025-03-10T13:30Z', '2025-03-10T13:31Z'];
  const bars = times.map((time, i) => ({
    t: Date.parse(time), open: 20 + i, high: 21 + i, low: 19 + i, close: 20 + i, volume: 1, partial: false,
  }));
  const result = aggregateSessions(bars, '2m');
  assert.deepEqual(result.map(({ t, volume, partial }) => [t, volume, partial]), [
    [bars[0].t, 2, false], [bars[2].t, 2, false],
  ]);
  const session = { symbol: 'AAPL', date: '2025-03-10', time: '09:30', interval: '2s' };
  assert.equal(olderWindow(session, '2025-03-10T09:30').previousSession, true);
  assert.equal(olderWindow(session, '2025-03-10T10:00').start, '2025-03-10T09:59');
  assert.deepEqual(tickWindowAt({ t: Date.parse('2025-11-28T17:59Z') }), {
    start: '2025-11-28T12:59', end: '2025-11-28T13:00', next: '2025-11-28T12:59',
  });
});
