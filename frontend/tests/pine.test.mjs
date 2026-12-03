import test from 'node:test';
import assert from 'node:assert/strict';
import catalog from '../data/indicators.json' with { type: 'json' };
import { runPine, pineExample } from '../lib/research/pine.ts';
import { buildStudy } from '../lib/research/studies.ts';
import { markToMarket } from '../lib/research/pine-backtest.ts';

const start = Date.UTC(2024, 3, 1, 13, 30);
function bars(prices) {
  return prices.map((close, i) => ({
    t: start + i * 60000,
    open: close - 0.25,
    high: close + 1,
    low: close - 1,
    close,
    volume: 100 + i,
    partial: false,
  }));
}

test('all catalog entries calculate on long synthetic OHLCV history', () => {
  const candles = bars(
    Array.from({ length: 240 }, (_, i) => 100 + i / 10 + Math.sin(i / 3) * 5),
  );
  assert.equal(new Set(catalog.map((row) => row.id)).size, catalog.length);
  for (const row of catalog) {
    const layer = buildStudy(row, candles, '1m');
    if (layer.profile) {
      const total = layer.profile.bins.reduce((sum, bin) => sum + bin.volume, 0);
      assert.ok(Math.abs(total - candles.reduce((sum, bar) => sum + bar.volume, 0)) < 0.0001);
    } else if (layer.levels) {
      assert.ok(layer.levels.length >= 2, row.name);
      assert.ok(layer.levels.every(({ price }) => Number.isFinite(price)), row.name);
    } else {
      assert.ok(layer.traces.length > 0, row.name);
      assert.ok(
        layer.traces.every(
          ({ values }) => values.length === candles.length && Number.isFinite(values.at(-1)),
        ),
        row.name,
      );
    }
  }
});

test('pasted indicators handle multiline declarations, history, input defaults, and warmup', () => {
  const candles = bars([1, 2, 3, 4]);
  const { layer, report } = runPine(
    `//@version=5
indicator("Fast // average",
    overlay = true)
len = input.int(2, "Length", minval=1)
plot(ta.sma(close[1], len), title="SMA", color=color.blue)
`,
    candles,
    '1m',
  );
  assert.equal(report, undefined);
  assert.equal(layer.label, 'Fast // average');
  assert.equal(layer.overlay, true);
  assert.deepEqual(layer.traces[0].values, [NaN, NaN, 1.5, 2.5]);
  assert.doesNotThrow(() => runPine(pineExample, candles, '1m'));
});

test('historical signals fill on the next open and compute realized P&L', () => {
  const candles = bars([9, 11, 12, 8, 7]);
  const { report } = runPine(
    `//@version=6
strategy("Cross", overlay=true)
if ta.crossover(close, 10)
    strategy.entry("Long", strategy.long)
if ta.crossunder(close, 10)
    strategy.close("Long")
plot(10)
`,
    candles,
    '1m',
  );
  assert.deepEqual(report.trades, [
    {
      side: 1,
      entry: { t: candles[2].t, price: 11.75 },
      exit: { t: candles[4].t, price: 6.75 },
      pnl: -5,
    },
  ]);
  assert.deepEqual(
    report.markers.map((marker) => marker.kind),
    ['buy', 'exit'],
  );
  assert.equal(report.pending, 0);
  assert.deepEqual(
    markToMarket(candles, report).map(({ strategy, benchmark }) => [strategy, benchmark]),
    [[0, 0.25], [0, 2.25], [0.25, 3.25], [-3.75, -0.75], [-5, -1.75]],
  );
});

test('incomplete fills and unsupported statements are reported explicitly', () => {
  const candles = bars([9, 11, 12, 8, 7]);
  candles[2].partial = true;
  const { report } = runPine(
    `strategy("Cross")
if ta.crossover(close, 10)
    strategy.entry("Long", strategy.long)
`,
    candles,
    '1m',
  );
  assert.equal(report.skipped, 1);
  assert.equal(report.open, null);
  assert.equal(report.markers.length, 0);
  assert.throws(
    () =>
      runPine(
        'strategy("Sample")\nstrategy.entry("L", strategy.long, limit=10)',
        candles,
        '1m',
      ),
    /Line 2: Unsupported argument "limit"/,
  );
  assert.throws(
    () =>
      runPine(
        'indicator("Sample")\nplot(request.security("SPY", "1D", close))',
        candles,
        '1m',
      ),
    /Line 2: Unsupported function "request.security"/,
  );
});
