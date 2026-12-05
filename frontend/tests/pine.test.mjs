import test from 'node:test';
import assert from 'node:assert/strict';
import { catalog } from './catalog.mjs';
import { runPine, pineExample } from '../lib/research/pine.ts';
import {
  calculateIndicator, indicatorInputs, indicatorPlots, indicatorVisible, styleIndicator,
} from '../lib/research/chart-indicator.ts';
import { markToMarket } from '../lib/research/pine-backtest.ts';
import { volumeProfile } from '../lib/research/volume-profile.ts';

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
  assert.equal(catalog.length, 25);
  for (const row of catalog) {
    const layer = calculateIndicator(row, candles, '1m');
    assert.equal(layer.warnings, undefined, row.name);
    if (layer.profile) {
      const total = volumeProfile(candles, layer.profile).rows.reduce((sum, r) => sum + r.up + r.down, 0);
      assert.ok(Math.abs(total - candles.reduce((sum, bar) => sum + bar.volume, 0)) < 0.0001);
    } else if (layer.levels) {
      assert.ok(layer.levels.length >= 2, row.name);
      assert.ok(layer.levels.every(({ price }) => Number.isFinite(price)), row.name);
    } else {
      assert.ok(layer.traces.length > 0, row.name);
      assert.ok(
        layer.traces.every(({ values }) => values.length === candles.length) &&
          layer.traces.some(({ values, guide }) => !guide && Number.isFinite(values.at(-1))),
        row.name,
      );
    }
  }
});

test('a new catalog formula composes candle fields, settings, and built-in functions', () => {
  const custom = {
    id: 'smoothed-range',
    name: 'Smoothed Range',
    short: 'Range',
    group: 'Volatility',
    color: '#095385',
    length: 2,
    parameters: { scale: 2 },
    formula: 'indicator("Smoothed Range")\nplot(ta.sma((close - open) * scale, length))',
  };
  const candles = bars([1, 2, 3, 4]);
  const layer = calculateIndicator(custom, candles, '1m');
  assert.equal(layer.id, custom.id);
  assert.equal(layer.traces[0].color, custom.color);
  assert.deepEqual(layer.traces[0].values, [NaN, 0.5, 0.5, 0.5]);
  assert.deepEqual(
    calculateIndicator({ ...custom, length: 3, parameters: { scale: 4 } }, candles, '1m')
      .traces[0].values,
    [NaN, NaN, 1, 1],
  );
  assert.throws(
    () => calculateIndicator({ ...custom, formula: 'strategy("Orders")' }, candles, '1m'),
    /Catalog formulas must use indicator/,
  );
  assert.throws(
    () => calculateIndicator({ ...custom, formula: 'indicator("Invalid")\nplot(no_such_input)' }, candles, '1m'),
    /Line 2: Unknown or unsupported name/,
  );
});

test('catalog inputs, plot styles, and intervals change rendering without changing defaults', () => {
  const sma = catalog.find(({ id }) => id === 'sma');
  const candles = bars([1, 2, 3, 4]);
  const preferences = { inputs: { length: 2, source: 'open' }, intervals: ['5m'] };
  assert.ok(indicatorInputs(sma).find(({ key }) => key === 'source').options.length > 1);
  assert.equal(indicatorVisible(preferences, '1m'), false);
  assert.equal(indicatorVisible(preferences, '5m'), true);
  const layer = calculateIndicator(sma, candles, '5m', preferences);
  assert.deepEqual(layer.traces[0].values, [NaN, 1.25, 2.25, 3.25]);
  assert.deepEqual(calculateIndicator(sma, candles, '5m').traces[0].values, [NaN, NaN, NaN, NaN]);
  const [plot] = indicatorPlots(layer);
  const styled = styleIndicator(layer, { [plot.key]: { color: '#010203', width: 3, dash: 'dotted' } });
  assert.equal(styled.traces[0].color, '#010203');
  assert.equal(styled.traces[0].width, 3);
  assert.equal(styled.traces[0].dash, 'dotted');
  assert.equal(styleIndicator(layer, { [plot.key]: { hidden: true } }).traces[0].hidden, true);
  // Styles saved with the earlier position-based key still apply.
  assert.equal(styleIndicator(layer, { 'trace:0:SMA': { color: '#040506' } }).traces[0].color, '#040506');
  assert.equal(layer.traces[0].color, sma.color);
});

test('SMA follows TradingView’s published length-three example and all candle sources', () => {
  const study = catalog.find(({ id }) => id === 'sma');
  const candles = bars([5, 6, 7, 8, 9]);
  const expected = {
    open: [5.75, 6.75, 7.75], high: [7, 8, 9], low: [5, 6, 7],
    close: [6, 7, 8], hl2: [6, 7, 8], hlc3: [6, 7, 8],
    ohlc4: [5.9375, 6.9375, 7.9375],
  };
  for (const [source, values] of Object.entries(expected)) {
    const layer = calculateIndicator(study, candles, '1m', { inputs: { length: 3, source } });
    assert.deepEqual(layer.traces[0].values, [NaN, NaN, ...values], source);
  }
  const unit = calculateIndicator(study, candles, '1m', { inputs: { length: 1 } });
  assert.deepEqual(unit.traces[0].values, [5, 6, 7, 8, 9]);
  const tooLong = calculateIndicator(study, candles, '1m', { inputs: { length: 6 } });
  assert.ok(tooLong.traces[0].values.every(Number.isNaN));
});

test('SMA smoothing operates on SMA output and shows bands only for the bands mode', () => {
  const study = catalog.find(({ id }) => id === 'sma');
  const candles = bars([1, 2, 3, 4, 5]);
  const calculate = (inputs) => calculateIndicator(study, candles, '1m', {
    inputs: { length: 2, smoothing_length: 2, ...inputs },
  }).traces;
  assert.deepEqual(calculate({ smoothing_type: 'SMA' })[1].values, [NaN, NaN, 2, 3, 4]);
  const bands = calculate({ smoothing_type: 'SMA + Bollinger Bands', smoothing_deviation: 2 });
  assert.deepEqual(bands[2].values, [NaN, NaN, 3, 4, 5]);
  assert.deepEqual(bands[3].values, [NaN, NaN, 1, 2, 3]);
  assert.ok(calculate({ smoothing_type: 'None' })[1].values.every(Number.isNaN));
});

test('Supertrend starts on the upper band and switches after price crosses it', () => {
  const study = catalog.find(({ id }) => id === 'supertrend');
  const layer = calculateIndicator(study, bars([10, 15]), '1m', { inputs: { length: 1, multiplier: 1 } });
  const [middle, up, down] = layer.traces;
  assert.equal(middle.hidden, true);
  assert.deepEqual(down.values, [12, NaN]);
  assert.deepEqual(up.values, [NaN, 9]);
  assert.deepEqual(down.breaks, [true, false]);
  assert.deepEqual(layer.fills.map((fill) => fill.label), ['Uptrend background', 'Downtrend background']);
});

test('Stochastic smooths %K before calculating %D', () => {
  const study = catalog.find(({ id }) => id === 'stoch');
  const layer = calculateIndicator(study, bars([1, 2, 4, 3, 5]), '1m', {
    inputs: { length: 2, smooth_k: 2, smoothing: 2 },
  });
  const raw = [NaN, 200 / 3, 75, 100 / 3, 75];
  assert.ok(Math.abs(layer.traces[0].values[2] - (raw[1] + raw[2]) / 2) < 1e-10);
  assert.ok(Math.abs(layer.traces[1].values[3] - (raw[1] + 2 * raw[2] + raw[3]) / 4) < 1e-10);
});

test('VWAP changes source and resets at the selected calendar anchor', () => {
  const study = catalog.find(({ id }) => id === 'vwap');
  const candles = bars([10, 20, 30]);
  candles[1].t += 24 * 3600000;
  candles[2].t += 7 * 24 * 3600000;
  candles.forEach((bar) => { bar.volume = 1; });
  const values = (anchor, source) => calculateIndicator(study, candles, '1m', {
    inputs: { anchor, source },
  }).traces[0].values;
  assert.deepEqual(values('Session', 'close'), [10, 20, 30]);
  assert.deepEqual(values('Week', 'close'), [10, 15, 30]);
  assert.deepEqual(values('Week', 'open'), [9.75, 14.75, 29.75]);
});

test('VWAP bands use volume-weighted deviation or percentage and reset with their anchor', () => {
  const study = catalog.find(({ id }) => id === 'vwap');
  const candles = bars([10, 20, 30]);
  candles.forEach((bar) => { bar.volume = 1; });
  candles[2].t += 24 * 3600000;
  const layer = calculateIndicator(study, candles, '1m', { inputs: { source: 'close' } });
  assert.deepEqual(layer.traces[0].values, [10, 15, 30]);
  assert.deepEqual(layer.traces[1].values, [10, 20, 30]);
  assert.deepEqual(layer.traces[2].values, [10, 10, 30]);
  const percent = calculateIndicator(study, candles, '1m', {
    inputs: { source: 'close', band_mode: 'Percentage', band_multiplier_1: 2 },
  });
  assert.deepEqual(percent.traces[1].values, [10.2, 15.3, 30.6]);
  candles[1].volume = 3;
  const weighted = calculateIndicator(study, candles, '1m', { inputs: { source: 'close' } });
  assert.equal(weighted.traces[0].values[1], 17.5);
  assert.ok(Math.abs(weighted.traces[1].values[1] - (17.5 + Math.sqrt(18.75))) < 1e-10);
  const hidden = calculateIndicator(study, candles, '1d', { inputs: { hide_daily: true } });
  assert.ok(hidden.traces.every((trace) => trace.values.every(Number.isNaN)));
});

test('ATR and Bollinger basis settings select different moving averages', () => {
  const candles = bars([1, 2, 4, 3, 5]);
  const atr = catalog.find(({ id }) => id === 'atr');
  const bb = catalog.find(({ id }) => id === 'bb');
  const get = (study, inputs) => calculateIndicator(study, candles, '1m', { inputs }).traces[0].values;
  assert.notDeepEqual(get(atr, { length: 2, smoothing: 'EMA' }), get(atr, { length: 2, smoothing: 'SMA' }));
  assert.notDeepEqual(get(bb, { length: 2, basis_type: 'EMA' }), get(bb, { length: 2, basis_type: 'SMA' }));
  assert.deepEqual(get(bb, { length: 2, basis_type: 'SMA' }), [NaN, 1.5, 3, 3.5, 4]);
});

test('each catalog input changes the calculated layer on representative data', () => {
  let seed = 7;
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  let price = 100;
  const candles = bars(Array.from({ length: 900 }, (_, i) => (price += (random() - 0.5) * 4) + 6 * Math.sin(i / 9)));
  candles.forEach((bar, i) => {
    bar.open = bar.close + Math.sin(i / 3);
    bar.high = bar.close + 2 + Math.sin(i / 5);
    bar.low = bar.close - 2 + Math.cos(i / 7);
    bar.volume = 100 + ((i * 37) % 91);
  });
  const spread = candles.map((bar, i) => ({ ...bar, t: bar.t + i * 9 * 3600000 }));
  const events = {
    earnings: [spread[200].t, spread[600].t],
    dividends: [new Date(spread[300].t).toISOString().slice(0, 10)],
    splits: [new Date(spread[450].t).toISOString().slice(0, 10)],
  };
  for (const row of catalog) {
    for (const field of indicatorInputs(row)) {
      const data = field.type === 'anchor' ? spread : candles;
      const interval = field.key === 'hide_daily' ? '1d' : '1m';
      // Switch on whatever this setting depends on.
      const baseline = {};
      for (const [key, allowed] of Object.entries(field.when ?? {})) {
        const current = indicatorInputs(row).find((item) => item.key === key).value;
        if (!allowed.includes(current)) baseline[key] = allowed[0];
      }
      const toggled = indicatorInputs(row).find((item) => item.toggle === field.key);
      const switcher = indicatorInputs(row).find((item) => item.key === field.toggle);
      if (switcher) baseline[switcher.key] = true;
      if (field.key === 'smoothing_deviation') baseline.smoothing_type = 'SMA + Bollinger Bands';
      if (field.key === 'smoothing_length') baseline.smoothing_type = 'SMA';
      if (field.key === 'wait_close') baseline.timeframe = '15m';
      if (field.key.startsWith('range_') || field.key.startsWith('pivot_')) baseline.divergence = true;
      const calculate = (inputs) => JSON.stringify(calculateIndicator(row, data, interval, { inputs }, { events }));
      const original = calculate(baseline);
      const alternatives = field.options
        ? field.options.map((option) => option.value).filter((value) => value !== (baseline[field.key] ?? field.value))
        : field.type === 'bool' ? [!(baseline[field.key] ?? field.value)]
          : field.type === 'color' ? ['#123456']
            : field.key.startsWith('pivot_') ? [20]
              : field.key === 'range_min' ? [30]
              : field.key === 'range_max' ? [8]
                : [Math.min(field.max ?? Infinity, field.value + Math.max(field.step ?? 1, field.key.endsWith('_level') ? 1 : 0))];
      for (const value of alternatives) {
        // A timeframe at or below the chart's, or an anchor with the same periods, can match the default.
        if (field.type === 'timeframe' && ['2s', '1m'].includes(value)) continue;
        if (field.type === 'anchor' && ['Decade', 'Century'].includes(value)) continue;
        const modified = calculate({ ...baseline, [field.key]: value });
        assert.ok(modified !== original, `${row.id}.${field.key}=${value} did not affect the layer${toggled ? ' (toggle)' : ''}`);
      }
    }
  }
});

test('indicator outputs match hand-calculated OHLCV examples', () => {
  const candles = bars([1, 2, 3, 4, 5, 6]);
  const value = (id, inputs = {}) => calculateIndicator(
    catalog.find((row) => row.id === id), candles, '1m', { inputs },
  );
  const near = (actual, expected, label) => assert.ok(Math.abs(actual - expected) < 1e-9, `${label}: ${actual} != ${expected}`);
  near(value('sma', { length: 2 }).traces[0].values[5], 5.5, 'SMA');
  near(value('ema', { length: 2 }).traces[0].values[5], 5.502057613168724, 'EMA');
  near(value('wma', { length: 2 }).traces[0].values[5], 17 / 3, 'WMA');
  near(value('vwma', { length: 2 }).traces[0].values[5], (5 * 104 + 6 * 105) / 209, 'VWMA');
  near(value('rsi', { length: 2 }).traces[0].values[5], 100, 'RSI');
  const bb = value('bb', { length: 2 }).traces;
  [5.5, 6.5, 4.5].forEach((expected, i) => near(bb[i].values[5], expected, 'Bollinger'));
  near(value('atr', { length: 2 }).traces[0].values[5], 2, 'ATR');
  near(value('cci', { length: 2 }).traces[0].values[5], 200 / 3, 'CCI');
  near(value('mfi', { length: 2 }).traces[0].values[5], 100, 'MFI');
  near(value('roc', { length: 2 }).traces[0].values[5], 50, 'ROC');
  near(value('obv').traces[0].values[5], 515, 'OBV');
  near(value('volume').traces[0].values[5], 105, 'Volume');
  const donchian = value('donchian', { length: 2 }).traces;
  [5.5, 7, 4].forEach((expected, i) => near(donchian[i].values[5], expected, 'Donchian'));
  const stoch = value('stoch', { length: 2, smooth_k: 1, smoothing: 1 }).traces;
  stoch.slice(0, 2).forEach((trace) => near(trace.values[5], 200 / 3, 'Stochastic'));
  const dmi = value('adx', { length: 2, adx_smoothing: 2 }).traces;
  [100, 50, 0].forEach((expected, i) => near(dmi[i].values[5], expected, 'DMI'));
  const macd = value('macd', { fast: 2, slow: 3, signal_length: 2 }).traces;
  [0.020276063100137076, 0.47080761316872355, 0.4505315500685865]
    .forEach((expected, i) => near(macd[i].values[5], expected, 'MACD'));
  near(value('sma-high', { length: 2 }).traces[0].values[5], 6.5, 'SMA high');
  near(value('sma-low', { length: 2 }).traces[0].values[5], 4.5, 'SMA low');
  near(value('sma-200', { length: 2 }).traces[0].values[5], 5.5, 'SMA 200');
  const levels = value('support-resistance', { length: 2 }).levels;
  assert.deepEqual(levels.map((level) => level.price), [4, 7]);
  const fib = value('fib', { length: 2 }).traces;
  near(fib[0].values[5], 7, 'Fibonacci first');
  near(fib[6].values[5], 4, 'Fibonacci last');
  const references = value('fibonacci-levels').levels;
  near(references[0].price, 7, 'Fibonacci reference high');
  near(references[6].price, 0, 'Fibonacci reference low');
  const profile = volumeProfile(candles, value('profile', { length: 2 }).profile);
  near(profile.rows.reduce((total, row) => total + row.up + row.down, 0), 615, 'Volume profile total');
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
