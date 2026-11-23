import assert from 'node:assert/strict';
import test from 'node:test';
import { aggregate } from '../lib/aggregate.ts';
import { evaluate, initialRules } from '../lib/research/rules.ts';
import { defaultSession, parseSession } from '../lib/market.ts';

const bar = (t, open, high, low, close, volume = 1) => ({
  t,
  open,
  high,
  low,
  close,
  volume,
  partial: false,
});

test('two-second trade buckets preserve OHLCV and leave an empty bucket absent', () => {
  assert.deepEqual(
    aggregate(
      [bar(100, 9, 9, 9, 9, 2), bar(1999, 11, 11, 11, 11, 6), bar(4000, 10, 10, 10, 10)],
      2000,
      0,
    ),
    [bar(0, 9, 11, 9, 11, 8), bar(4000, 10, 10, 10, 10)],
  );
});
test('two-minute aggregation flags a missing minute and preserves a source partial', () => {
  const rows = [
    bar(60000, 9, 10, 8, 9),
    bar(120000, 10, 12, 9, 11),
    { ...bar(180000, 11, 12, 10, 12), partial: true },
  ];
  const result = aggregate(rows, 120000, 0, 2);
  assert.deepEqual(result, [
    { ...bar(0, 9, 10, 8, 9), partial: true },
    { ...bar(120000, 10, 12, 9, 12, 2), partial: true },
  ]);
});
test('rules use the next open, handle ambiguous exits conservatively and charge round-trip costs once', () => {
  const rows = [
    bar(0, 99, 100, 98, 99),
    bar(60000, 100, 105, 99, 103),
    bar(120000, 101, 106, 97, 104),
  ];
  const outcomes = evaluate(rows, '1m', initialRules, 5);
  assert.equal(outcomes[0].state, 'Insufficient data');
  assert.equal(outcomes[1].state, 'Passed');
  assert.ok(Math.abs(outcomes[1].net + 0.55) < 1e-9);
  assert.equal(outcomes[1].net, outcomes[1].baseline);
  assert.equal(outcomes[2].state, 'Insufficient data');
  assert.equal(
    evaluate([rows[0], rows[1], { ...rows[2], t: 180000 }], '1m', initialRules)[1].state,
    'Insufficient data',
  );
});
test('default session respects Eastern time and weekly closure, and invalid dates are rejected', () => {
  assert.equal(defaultSession(new Date('2024-04-01T12:00:00Z')).date, '2024-03-29');
  assert.equal(parseSession(new URLSearchParams('date=2024-02-31')), null);
  assert.equal(parseSession(new URLSearchParams('interval=1s')), null);
  assert.equal(parseSession(new URLSearchParams('time=16:00')), null);
});

test('dip and recovery requires a down candle, a lower low and a recovered close', () => {
  const bars = [
    bar(0, 101, 102, 98, 99),
    bar(60000, 99, 101, 97, 100),
    bar(120000, 100, 100.3, 99.8, 100.2),
  ];
  const rules = { ...initialRules, trigger: 'bounce' };
  const signal = evaluate(bars, '1m', rules, 5)[1];
  assert.equal(signal.state, 'Passed');
  assert.equal(signal.trade.entry, 100);
  assert.equal(signal.trade.exitReason, 'Bar close');
  assert.equal(signal.trade.barTime, 120000);
  assert.equal(evaluate(bars, '1m', { ...rules, higherVolume: true })[1].state, 'Failed');
  assert.equal(
    evaluate([{ ...bars[0], open: 98 }, ...bars.slice(1)], '1m', rules)[1].state,
    'Failed',
  );
});

test('custom conditions, confirmation, time exit and opening gaps use the specified bars', () => {
  const rows = [
    bar(0, 10, 11, 9, 10),
    bar(60000, 10, 12, 10, 11),
    bar(120000, 11, 12, 10, 12),
    bar(180000, 12, 12.5, 11.8, 12.3),
    bar(240000, 10, 13, 9, 12.5),
  ];
  const rules = {
    ...initialRules,
    trigger: 'custom',
    conditions: [{ field: 'close', operator: 'above', previous: 'open' }],
    entry: 'confirmation',
    holdBars: 2,
    useTarget: false,
    useStop: false,
  };
  const example = evaluate(rows, '1m', rules)[1];
  assert.equal(example.trade.entry, 12);
  assert.equal(example.trade.exitTime, 240000);
  assert.equal(example.trade.exit, 12.5);
  const gap = evaluate(rows, '1m', { ...rules, useStop: true, stopPct: 5 })[1];
  assert.equal(gap.trade.exitReason, 'Stop loss');
  assert.equal(gap.trade.exit, 10);
  assert.equal(evaluate(rows, '1m', { ...rules, higherVolume: true })[1].cause, 'volume');
  assert.equal(evaluate(rows.slice(0, -1), '1m', rules)[1].cause, 'history');
});
