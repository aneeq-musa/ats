// Every catalog indicator is compared candle by candle with a second implementation written
// directly from its published definition. Nothing here reuses the application's series math.
import test from 'node:test';
import assert from 'node:assert/strict';
import { catalog, indicator } from './catalog.mjs';
import {
  calculateIndicator, indicatorInputs, indicatorPlots, indicatorSummary, needsEvents,
  styleIndicator, validInput,
} from '../lib/research/chart-indicator.ts';
import { volumeProfile } from '../lib/research/volume-profile.ts';

// Three regular sessions of one-minute candles from a repeatable random walk.
function market(days = 3, perDay = 390) {
  let seed = 20240401;
  const random = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  let last = 100;
  const bars = [];
  for (let day = 0; day < days; day++) {
    for (let i = 0; i < perDay; i++) {
      const open = last + (random() - 0.5) * 0.4;
      const close = open + (random() - 0.5) * 1.6;
      bars.push({
        t: Date.UTC(2024, 3, 1 + day, 13, 30) + i * 60000,
        open, close,
        high: Math.max(open, close) + random(),
        low: Math.min(open, close) - random(),
        volume: 100 + Math.floor(random() * 900),
        partial: false,
      });
      last = close;
    }
  }
  return bars;
}
const bars = market();
const N = bars.length;
const open = bars.map((b) => b.open), high = bars.map((b) => b.high), low = bars.map((b) => b.low);
const close = bars.map((b) => b.close), volume = bars.map((b) => b.volume);
const hlc3 = bars.map((b) => (b.high + b.low + b.close) / 3);

// ---- reference math ----
const each = (f) => Array.from({ length: N }, (_, i) => f(i));
const window = (v, i, n) => {
  if (i + 1 < n) return null;
  const w = v.slice(i - n + 1, i + 1);
  return w.every(Number.isFinite) ? w : null;
};
const over = (v, n, f) => each((i) => { const w = window(v, i, n); return w ? f(w) : NaN; });
const total = (w) => w.reduce((a, b) => a + b, 0);
const SMA = (v, n) => over(v, n, (w) => total(w) / n);
const WMA = (v, n) => over(v, n, (w) => total(w.map((x, k) => x * (k + 1))) / total(w.map((_, k) => k + 1)));
const VWMA = (v, n) => {
  const money = SMA(each((i) => v[i] * volume[i]), n), size = SMA(volume, n);
  return each((i) => money[i] / size[i]);
};
function recursive(v, n, alpha, seedWithAverage) {
  const out = new Array(N).fill(NaN);
  const first = v.findIndex(Number.isFinite);
  if (first < 0) return out;
  const start = seedWithAverage ? first + n - 1 : first;
  if (start >= N) return out;
  out[start] = seedWithAverage ? total(v.slice(first, start + 1)) / n : v[first];
  for (let i = start + 1; i < N; i++) out[i] = alpha * v[i] + (1 - alpha) * out[i - 1];
  return out;
}
const EMA = (v, n) => recursive(v, n, 2 / (n + 1), false);
const RMA = (v, n) => recursive(v, n, 1 / n, true);
const average = { SMA, EMA, RMA, WMA, VWMA };
const STDEV = (v, n) => over(v, n, (w) => {
  const m = total(w) / n;
  return Math.sqrt(total(w.map((x) => (x - m) ** 2)) / n);
});
const HIGHEST = (v, n) => over(v, n, (w) => Math.max(...w));
const LOWEST = (v, n) => over(v, n, (w) => Math.min(...w));
const previous = (v, n = 1) => each((i) => (i >= n ? v[i - n] : NaN));
const TR = (includeFirst) => each((i) => i === 0
  ? (includeFirst ? high[0] - low[0] : NaN)
  : Math.max(high[i] - low[i], Math.abs(high[i] - close[i - 1]), Math.abs(low[i] - close[i - 1])));
function RSI(v, n) {
  const gain = each((i) => (i ? Math.max(v[i] - v[i - 1], 0) : NaN));
  const loss = each((i) => (i ? Math.max(v[i - 1] - v[i], 0) : NaN));
  const g = RMA(gain, n), l = RMA(loss, n);
  return each((i) => (l[i] === 0 ? 100 : 100 - 100 / (1 + g[i] / l[i])));
}

function same(actual, expected, label, tolerance = 1e-7) {
  assert.equal(actual.length, expected.length, `${label}: length`);
  for (let i = 0; i < expected.length; i++) {
    const a = actual[i], e = expected[i];
    if (!Number.isFinite(e)) assert.ok(!Number.isFinite(a), `${label}[${i}]: expected no value, got ${a}`);
    else assert.ok(Math.abs(a - e) <= tolerance * Math.max(1, Math.abs(e)), `${label}[${i}]: ${a} != ${e}`);
  }
}
const run = (id, inputs, interval = '1m', candles = bars, environment) =>
  calculateIndicator(indicator(id), candles, interval, { inputs }, environment);
const trace = (layer, label) => {
  const found = layer.traces.find((item) => item.label === label);
  assert.ok(found, `${layer.id} has no plot "${label}" (${layer.traces.map((t) => t.label)})`);
  return found;
};
const plot = (layer, label) => trace(layer, label).values;
const sources = {
  open, high, low, close, volume, hlc3,
  hl2: bars.map((b) => (b.high + b.low) / 2),
  ohlc4: bars.map((b) => (b.open + b.high + b.low + b.close) / 4),
  hlcc4: bars.map((b) => (b.high + b.low + 2 * b.close) / 4),
};

// ---- one test per indicator ----
const verified = new Set();
function indicatorTest(id, name, body) {
  verified.add(id);
  test(`${id}: ${name}`, body);
}

for (const id of ['sma', 'sma-200']) {
  indicatorTest(id, 'average of every source, with each smoothing type', () => {
    const length = id === 'sma' ? 20 : 200;
    same(plot(run(id), 'SMA'), SMA(close, length), id);
    for (const [source, values] of Object.entries(sources)) {
      same(plot(run(id, { source, length: 7 }), 'SMA'), SMA(values, 7), source);
    }
    const base = SMA(close, length);
    for (const kind of Object.keys(average)) {
      const layer = run(id, { smoothing_type: kind, smoothing_length: 9 });
      same(plot(layer, 'Smoothing'), average[kind](base, 9), kind);
      assert.ok(plot(layer, 'Smoothing upper band').every(Number.isNaN));
    }
    const layer = run(id, { smoothing_type: 'SMA + Bollinger Bands', smoothing_length: 9, smoothing_deviation: 1.5 });
    const middle = SMA(base, 9), spread = STDEV(base, 9);
    same(plot(layer, 'Smoothing upper band'), each((i) => middle[i] + 1.5 * spread[i]), 'upper');
    same(plot(layer, 'Smoothing lower band'), each((i) => middle[i] - 1.5 * spread[i]), 'lower');
  });
}

for (const [id, title, series] of [['sma-high', 'SMA High', high], ['sma-low', 'SMA Low', low]]) {
  indicatorTest(id, 'average of highs or lows, colored by direction', () => {
    const expected = SMA(series, 20);
    const result = trace(run(id), title);
    same(result.values, expected, id);
    expected.forEach((v, i) => {
      if (!Number.isFinite(v)) return;
      const color = v > expected[i - 1] ? '#00ff13' : v < expected[i - 1] ? '#ff0000' : indicator(id).color;
      assert.equal(result.colors[i], color, `${id} color ${i}`);
    });
    const plain = trace(run(id, { color_by_direction: false }), title);
    assert.ok(plain.colors.every((c) => c === indicator(id).color));
    same(plot(run(id, { source: 'close', length: 5 }), title), SMA(close, 5), 'source');
  });
}

indicatorTest('ema', 'seeded with the first value, as ta.ema is', () => {
  same(plot(run('ema'), 'EMA'), EMA(close, 20), 'ema');
  same(plot(run('ema', { source: 'hl2', length: 50 }), 'EMA'), EMA(sources.hl2, 50), 'hl2');
  same(plot(run('ema', { smoothing_type: 'WMA', smoothing_length: 5 }), 'Smoothing'), WMA(EMA(close, 20), 5), 'smooth');
});
indicatorTest('vwma', 'volume weighted', () => {
  same(plot(run('vwma'), 'VWMA'), VWMA(close, 20), 'vwma');
  same(plot(run('vwma', { source: 'low', length: 3 }), 'VWMA'), VWMA(low, 3), 'low');
});
indicatorTest('wma', 'linearly weighted', () => {
  same(plot(run('wma'), 'WMA'), WMA(close, 20), 'wma');
  same(plot(run('wma', { source: 'open', length: 33 }), 'WMA'), WMA(open, 33), 'open');
});

function sessionVwap(source, keyOf) {
  let key, rows = [];
  return each((i) => {
    if (keyOf(i) !== key) { key = keyOf(i); rows = []; }
    rows.push(i);
    const size = total(rows.map((k) => volume[k]));
    const mean = total(rows.map((k) => source[k] * volume[k])) / size;
    const variance = total(rows.map((k) => volume[k] * (source[k] - mean) ** 2)) / size;
    return [mean, Math.sqrt(variance)];
  });
}
indicatorTest('vwap', 'anchored VWAP with deviation and percentage bands', () => {
  const stats = sessionVwap(hlc3, (i) => new Date(bars[i].t).getUTCDate());
  const layer = run('vwap', { band_2: true, band_3: true });
  same(plot(layer, 'VWAP'), stats.map(([m]) => m), 'vwap');
  for (const [n, multiple] of [[1, 1], [2, 2], [3, 3]]) {
    same(plot(layer, `Upper band ${n}`), stats.map(([m, s]) => m + multiple * s), `upper ${n}`, 1e-6);
    same(plot(layer, `Lower band ${n}`), stats.map(([m, s]) => m - multiple * s), `lower ${n}`, 1e-6);
  }
  same(plot(run('vwap', { band_mode: 'Percentage', band_multiplier_1: 2 }), 'Upper band 1'), stats.map(([m]) => m * 1.02), 'percent');
  const week = sessionVwap(close, () => 'one week');
  for (const anchor of ['Week', 'Month', 'Quarter', 'Year', 'Decade', 'Century']) {
    same(plot(run('vwap', { anchor, source: 'close' }), 'VWAP'), week.map(([m]) => m), anchor);
  }
  assert.equal(layer.fills.length, 3);
});
indicatorTest('vwap', 'earnings, dividend and split anchors', () => {
  const events = { earnings: [bars[500].t - 30000], dividends: ['2024-04-02'], splits: [] };
  const expected = (start) => sessionVwap(hlc3, (i) => i >= start).map(([m], i) => (i >= start ? m : NaN));
  assert.equal(needsEvents(indicator('vwap'), { inputs: { anchor: 'Earnings' } }), true);
  assert.equal(needsEvents(indicator('vwap')), false);
  same(plot(run('vwap', { anchor: 'Earnings' }, '1m', bars, { events }), 'VWAP'), expected(500), 'earnings');
  same(plot(run('vwap', { anchor: 'Dividends' }, '1m', bars, { events }), 'VWAP'), expected(390), 'dividends');
  const none = run('vwap', { anchor: 'Splits' }, '1m', bars, { events });
  assert.ok(plot(none, 'VWAP').every(Number.isNaN));
  assert.match(none.warnings[0], /No splits date/);
  assert.match(run('vwap', { anchor: 'Earnings' }).warnings[0], /not loaded/);
  assert.match(
    run('vwap', { anchor: 'Dividends' }, '1m', bars.slice(400), { events }).warnings[0], /older than the loaded/);
});

indicatorTest('rsi', 'Wilder smoothing of gains and losses', () => {
  same(plot(run('rsi'), 'RSI'), RSI(close, 14), 'rsi');
  same(plot(run('rsi', { source: 'ohlc4', length: 2 }), 'RSI'), RSI(sources.ohlc4, 2), 'source');
  same(plot(run('rsi', { smoothing_type: 'SMA', smoothing_length: 14 }), 'Smoothing'), SMA(RSI(close, 14), 14), 'ma');
  const layer = run('rsi', { upper_level: 80, lower_level: 25 });
  assert.equal(plot(layer, 'Upper band')[0], 80);
  assert.equal(plot(layer, 'Lower band')[0], 25);
  const flat = bars.slice(0, 20).map((b) => ({ ...b, open: 5, high: 5, low: 5, close: 5 }));
  assert.equal(plot(run('rsi', {}, '1m', flat), 'RSI').at(-1), 100);
});
indicatorTest('rsi', 'regular divergence marks pivots where price and RSI disagree', () => {
  const rsi = RSI(close, 14);
  const isPivot = (v, p, sign) => p >= 5 && p + 5 < N && Number.isFinite(v[p - 5]) &&
    [1, 2, 3, 4, 5].every((k) => sign * v[p] >= sign * v[p - k] && sign * v[p] > sign * v[p + k]);
  for (const [label, sign, price] of [['Bullish divergence', -1, low], ['Bearish divergence', 1, high]]) {
    const pivots = each((i) => i).filter((p) => isPivot(rsi, p, sign));
    const expected = new Array(N).fill(NaN);
    pivots.forEach((p, k) => {
      const q = pivots[k - 1];
      if (q === undefined) return;
      const gap = p - q - 1;
      const diverges = sign < 0 ? price[p] < price[q] && rsi[p] > rsi[q] : price[p] > price[q] && rsi[p] < rsi[q];
      if (diverges && gap >= 5 && gap <= 60) expected[p] = rsi[p];
    });
    assert.ok(expected.some(Number.isFinite), label);
    same(plot(run('rsi', { divergence: true }), label), expected, label);
    assert.ok(plot(run('rsi'), label).every(Number.isNaN));
  }
});

indicatorTest('macd', 'both moving average types and four histogram colors', () => {
  for (const oscillator of ['EMA', 'SMA']) {
    for (const signalKind of ['EMA', 'SMA']) {
      const fast = average[oscillator](close, 12), slow = average[oscillator](close, 26);
      const line = each((i) => fast[i] - slow[i]);
      const signal = average[signalKind](line, 9);
      const layer = run('macd', { oscillator_ma: oscillator, signal_ma: signalKind });
      same(plot(layer, 'MACD'), line, 'line');
      same(plot(layer, 'Signal'), signal, 'signal');
      same(plot(layer, 'Histogram'), each((i) => line[i] - signal[i]), 'histogram');
    }
  }
  const histogram = trace(run('macd'), 'Histogram');
  histogram.values.forEach((v, i) => {
    if (!Number.isFinite(v) || !i) return;
    const rising = v > histogram.values[i - 1];
    assert.equal(histogram.colors[i], v >= 0 ? (rising ? '#26a69a' : '#b2dfdb') : (rising ? '#ffcdd2' : '#ff5252'));
  });
  same(plot(run('macd', { fast: 5, slow: 35, signal_length: 5, source: 'hl2' }), 'MACD'),
    each((i) => EMA(sources.hl2, 5)[i] - EMA(sources.hl2, 35)[i]), 'custom');
});
indicatorTest('bb', 'population standard deviation around every basis type', () => {
  for (const kind of Object.keys(average)) {
    const middle = average[kind](close, 20), spread = STDEV(close, 20);
    const layer = run('bb', { basis_type: kind, deviations: 2.5 });
    same(plot(layer, 'BB'), middle, kind);
    same(plot(layer, 'Upper'), each((i) => middle[i] + 2.5 * spread[i]), 'upper', 1e-6);
    same(plot(layer, 'Lower'), each((i) => middle[i] - 2.5 * spread[i]), 'lower', 1e-6);
  }
  assert.equal(run('bb').fills.length, 1);
});
indicatorTest('stoch', 'smoothed %K and %D', () => {
  const top = HIGHEST(high, 14), bottom = LOWEST(low, 14);
  const raw = each((i) => (100 * (close[i] - bottom[i])) / (top[i] - bottom[i]));
  for (const [k, d] of [[3, 3], [1, 3], [5, 2]]) {
    const layer = run('stoch', { smooth_k: k, smoothing: d });
    same(plot(layer, '%K'), SMA(raw, k), '%K');
    same(plot(layer, '%D'), SMA(SMA(raw, k), d), '%D');
  }
});
indicatorTest('adx', 'directional movement as ta.dmi computes it', () => {
  for (const [di, smoothing] of [[14, 14], [7, 21]]) {
    const range = RMA(TR(false), di);
    const move = (sign) => each((i) => {
      if (!i) return NaN;
      const up = high[i] - high[i - 1], down = low[i - 1] - low[i];
      const [mine, other] = sign > 0 ? [up, down] : [down, up];
      return mine > other && mine > 0 ? mine : 0;
    });
    const plus = RMA(move(1), di).map((v, i) => (100 * v) / range[i]);
    const minus = RMA(move(-1), di).map((v, i) => (100 * v) / range[i]);
    const dx = each((i) => Math.abs(plus[i] - minus[i]) / (plus[i] + minus[i] || 1));
    const layer = run('adx', { length: di, adx_smoothing: smoothing });
    same(plot(layer, '+DI'), plus, '+DI');
    same(plot(layer, '−DI'), minus, '-DI');
    same(plot(layer, 'ADX'), RMA(dx, smoothing).map((v) => 100 * v), 'ADX');
  }
});
indicatorTest('atr', 'true range under each smoothing', () => {
  for (const kind of ['RMA', 'SMA', 'EMA', 'WMA']) {
    same(plot(run('atr', { smoothing: kind }), 'ATR'), average[kind](TR(true), 14), kind);
  }
});
indicatorTest('volume', 'columns, candle coloring and moving average', () => {
  const layer = run('volume');
  assert.equal(layer.replaces, 'volume');
  assert.equal(layer.format, 'volume');
  same(plot(layer, 'Volume'), volume, 'volume');
  trace(layer, 'Volume').colors.forEach((c, i) => assert.equal(c, close[i] >= open[i] ? '#26a69a' : '#ef5350'));
  trace(run('volume', { color_previous: true }), 'Volume').colors.forEach((c, i) => {
    if (i) assert.equal(c, close[i] >= close[i - 1] ? '#26a69a' : '#ef5350');
  });
  assert.ok(plot(layer, 'Volume MA').every(Number.isNaN));
  for (const kind of Object.keys(average)) {
    same(plot(run('volume', { show_ma: true, ma_type: kind, ma_length: 11 }), 'Volume MA'), average[kind](volume, 11), kind);
  }
});

function referenceProfile(candles, rows) {
  const bottom = Math.min(...candles.map((b) => b.low)), top = Math.max(...candles.map((b) => b.high));
  const step = (top - bottom) / rows;
  return Array.from({ length: rows }, (_, r) => {
    const from = bottom + r * step, to = from + step;
    const share = (b) => (b.volume * Math.max(0, Math.min(b.high, to) - Math.max(b.low, from))) / (b.high - b.low);
    return {
      up: total(candles.filter((b) => b.close >= b.open).map(share)),
      down: total(candles.filter((b) => b.close < b.open).map(share)),
    };
  });
}
indicatorTest('profile', 'volume at price, point of control and value area', () => {
  const layer = run('profile');
  const check = (result, candles, rows) => referenceProfile(candles, rows).forEach((row, r) => {
    assert.ok(Math.abs(result.rows[r].up - row.up) < 1e-6 && Math.abs(result.rows[r].down - row.down) < 1e-6, `row ${r}`);
  });
  const all = volumeProfile(bars, layer.profile, [10, 20]);
  check(all, bars, 24);
  const sizes = all.rows.map((r) => r.up + r.down);
  assert.equal(sizes[all.poc], Math.max(...sizes));
  const inside = total(sizes.slice(all.valueLow, all.valueHigh + 1));
  assert.ok(inside >= total(sizes) * 0.7 - 1e-6);
  const smallestEdge = Math.min(...[all.valueLow, all.valueHigh].filter((i) => i !== all.poc).map((i) => sizes[i]));
  assert.ok(inside - smallestEdge < total(sizes) * 0.7, 'value area is no larger than needed');
  check(volumeProfile(bars, run('profile', { range: 'Visible range', length: 10 }).profile, [100, 250]), bars.slice(100, 250), 10);
  check(volumeProfile(bars, run('profile', { range: 'Last candles', lookback: 60 }).profile), bars.slice(-60), 24);
  const priced = volumeProfile(bars, run('profile', { row_layout: 'Price per row', row_size: 0.5 }).profile);
  assert.ok(Math.abs(priced.rows[0].high - priced.rows[0].low - 0.5) < 1e-9);
  assert.ok(priced.rows.at(-1).high >= Math.max(...high));
  // Hand example: volumes 10, 50, 30, 5, 5 reach 70% as the control row plus the row above.
  const stack = [10, 50, 30, 5, 5].map((v, i) => ({ t: i, open: i, close: i + 1, low: i, high: i + 1, volume: v, partial: false }));
  const result = volumeProfile(stack, run('profile', { length: 5 }).profile);
  assert.deepEqual([result.poc, result.valueLow, result.valueHigh], [1, 1, 2]);
  const options = run('profile', { volume_mode: 'Delta', placement: 'Left', width: 55, show_poc: false }).profile;
  assert.deepEqual([options.volume, options.placement, options.width, options.showPoc], ['delta', 'left', 55, false]);
});

const ratios = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
const names = ratios.map((r) => `${Number((r * 100).toFixed(1))}%`);
indicatorTest('fib', 'retracement of the lookback swing in either direction', () => {
  for (const [candles, length] of [[bars, 50], [bars.slice(0, 700), 200]]) {
    const from = candles.length - length;
    const part = candles.slice(from);
    const top = Math.max(...part.map((b) => b.high)), bottom = Math.min(...part.map((b) => b.low));
    const rising = part.findLastIndex((b) => b.high === top) > part.findLastIndex((b) => b.low === bottom);
    for (const reverse of [false, true]) {
      const zero = rising !== reverse ? top : bottom, one = rising !== reverse ? bottom : top;
      const layer = run('fib', { length, reverse }, '1m', candles);
      ratios.forEach((ratio, k) => same(plot(layer, names[k]),
        candles.map((_, i) => (i >= from ? zero + (one - zero) * ratio : NaN)), names[k]));
    }
  }
  const extended = run('fib', { extend_left: true, show_1618: true, show_500: false, level_236: 0.25 });
  assert.ok(plot(extended, '161.8%').every(Number.isFinite));
  assert.ok(plot(extended, '50%').every(Number.isNaN));
  assert.ok(plot(extended, '25%').every(Number.isFinite));
});
indicatorTest('fibonacci-levels', 'levels across the loaded range or a lookback', () => {
  for (const lookback of [0, 100]) {
    const part = lookback ? bars.slice(-lookback) : bars;
    const top = Math.max(...part.map((b) => b.high)), bottom = Math.min(...part.map((b) => b.low));
    const layer = run('fibonacci-levels', { lookback });
    assert.deepEqual(layer.levels.map((l) => l.label), names.map((n) => `Fib ${n}`));
    same(layer.levels.map((l) => l.price), ratios.map((r) => top - (top - bottom) * r), 'levels');
    const flipped = run('fibonacci-levels', { lookback, reverse: true, show_4236: true });
    same([flipped.levels[0].price, flipped.levels.at(-1).price], [bottom, bottom + (top - bottom) * 4.236], 'reverse');
  }
});
indicatorTest('support-resistance', 'extremes of the lookback by wick or close', () => {
  const prices = (inputs) => run('support-resistance', inputs).levels.map((l) => l.price);
  same(prices({}), [Math.min(...low.slice(-20)), Math.max(...high.slice(-20))], 'wicks');
  same(prices({ basis: 'Closes', length: 100 }), [Math.min(...close.slice(-100)), Math.max(...close.slice(-100))], 'closes');
  assert.equal(prices({ show_support: false }).length, 1);
  assert.equal(prices({ show_support: false, show_resistance: false }).length, 0);
});
indicatorTest('obv', 'cumulative signed volume and smoothing', () => {
  let running = 0;
  const expected = each((i) => (running += i ? Math.sign(close[i] - close[i - 1]) * volume[i] : 0));
  same(plot(run('obv'), 'OBV'), expected, 'obv');
  same(plot(run('obv', { smoothing_type: 'EMA', smoothing_length: 21 }), 'Smoothing'), EMA(expected, 21), 'smooth');
});
indicatorTest('cci', 'typical price distance in mean deviations', () => {
  const cci = (v, n, constant) => {
    const mean = SMA(v, n);
    return over(v, n, (w) => {
      const m = total(w) / n;
      return (w.at(-1) - m) / (constant * (total(w.map((x) => Math.abs(x - m))) / n));
    }).map((x, i) => (Number.isFinite(mean[i]) ? x : NaN));
  };
  assert.equal(indicatorSummary(indicator('cci')), '20 hlc3');
  same(plot(run('cci'), 'CCI'), cci(hlc3, 20, 0.015), 'cci');
  same(plot(run('cci', { source: 'close', length: 9, constant: 0.02 }), 'CCI'), cci(close, 9, 0.02), 'custom');
});
indicatorTest('mfi', 'money flow ratio of typical price', () => {
  for (const n of [14, 5]) {
    const expected = each((i) => {
      if (i < n) return NaN;
      let up = 0, down = 0;
      for (let k = i - n + 1; k <= i; k++) {
        if (hlc3[k] > hlc3[k - 1]) up += hlc3[k] * volume[k];
        if (hlc3[k] < hlc3[k - 1]) down += hlc3[k] * volume[k];
      }
      return down === 0 ? (up === 0 ? 50 : 100) : 100 - 100 / (1 + up / down);
    });
    same(plot(run('mfi', { length: n }), 'MFI'), expected, 'mfi');
  }
});
indicatorTest('roc', 'percentage change over the length', () => {
  for (const [source, n] of [['close', 12], ['high', 1]]) {
    const past = previous(sources[source], n);
    same(plot(run('roc', { source, length: n }), 'ROC'), each((i) => (100 * (sources[source][i] - past[i])) / past[i]), source);
  }
});
indicatorTest('donchian', 'channel extremes and midline', () => {
  for (const n of [20, 55]) {
    const top = HIGHEST(high, n), bottom = LOWEST(low, n);
    const layer = run('donchian', { length: n });
    same(plot(layer, 'Upper'), top, 'upper');
    same(plot(layer, 'Lower'), bottom, 'lower');
    same(plot(layer, 'Donchian'), each((i) => (top[i] + bottom[i]) / 2), 'basis');
  }
});
indicatorTest('supertrend', 'trailing bands and direction as published', () => {
  for (const [length, factor] of [[10, 3], [3, 1.5]]) {
    const atr = RMA(TR(true), length);
    const upper = [], lower = [], line = new Array(N).fill(NaN), isUp = [];
    for (let i = 0; i < N; i++) {
      if (!Number.isFinite(atr[i])) { upper[i] = lower[i] = NaN; continue; }
      const middle = (high[i] + low[i]) / 2;
      const basicUpper = middle + factor * atr[i], basicLower = middle - factor * atr[i];
      const first = !Number.isFinite(atr[i - 1] ?? NaN);
      upper[i] = first || basicUpper < upper[i - 1] || close[i - 1] > upper[i - 1] ? basicUpper : upper[i - 1];
      lower[i] = first || basicLower > lower[i - 1] || close[i - 1] < lower[i - 1] ? basicLower : lower[i - 1];
      if (first) isUp[i] = false;
      else if (line[i - 1] === upper[i - 1]) isUp[i] = close[i] > upper[i];
      else isUp[i] = !(close[i] < lower[i]);
      line[i] = isUp[i] ? lower[i] : upper[i];
    }
    const layer = run('supertrend', { length, multiplier: factor });
    same(plot(layer, 'Up trend'), each((i) => (isUp[i] === true ? line[i] : NaN)), 'up');
    same(plot(layer, 'Down trend'), each((i) => (isUp[i] === false ? line[i] : NaN)), 'down');
    assert.ok(isUp.includes(true) && isUp.includes(false));
  }
});

// ---- behaviour every indicator shares ----
test('every catalog indicator has its own reference test', () => {
  assert.deepEqual(catalog.map((row) => row.id).filter((id) => !verified.has(id)), []);
});

test('settings metadata is well formed and every default is valid', () => {
  for (const row of catalog) {
    const fields = indicatorInputs(row);
    const keys = new Set(fields.map((field) => field.key));
    for (const key of Object.keys(row.inputs)) assert.ok(keys.has(key), `${row.id}.${key} has no default value`);
    for (const field of fields) {
      assert.ok(row.inputs[field.key], `${row.id}.${field.key} has a value but no input definition`);
      assert.ok(validInput(field, field.value), `${row.id}.${field.key} default is invalid`);
      for (const other of [field.toggle, field.wait, ...Object.keys(field.when ?? {})]) {
        if (other) assert.ok(keys.has(other), `${row.id}.${field.key} refers to missing ${other}`);
      }
      if (field.type === 'int') assert.equal(validInput(field, field.value + 0.5), false);
      if (field.max !== undefined) assert.equal(validInput(field, field.max + 1), false);
      if (field.type === 'color') assert.equal(validInput(field, 'red'), false);
      if (field.options) assert.equal(validInput(field, 'nonsense'), false);
    }
    assert.ok(JSON.stringify(row.inputs).length < 32768 && JSON.stringify(row.parameters).length < 16384);
  }
});

test('every setting works at its limits on a long history without errors', () => {
  const long = market(40);
  for (const row of catalog) {
    for (const field of indicatorInputs(row)) {
      for (const value of [field.min, field.max]) {
        if (value === undefined) continue;
        assert.doesNotThrow(() => calculateIndicator(row, long, '1m', {
          inputs: { smoothing_type: 'SMA + Bollinger Bands', divergence: true, [field.key]: value },
        }), `${row.id}.${field.key}=${value}`);
      }
    }
    assert.doesNotThrow(() => calculateIndicator(row, [], '1m'), `${row.id} without candles`);
    assert.doesNotThrow(() => calculateIndicator(row, long.slice(0, 1), '1m'), `${row.id} with one candle`);
  }
});

test('no value changes when later candles arrive', () => {
  // Windows anchored on the newest candle (fib, levels, profile) and pivot markers move by design.
  const moving = new Set(['fib', 'fibonacci-levels', 'support-resistance', 'profile']);
  for (const row of catalog.filter((item) => !moving.has(item.id))) {
    const full = calculateIndicator(row, bars, '1m');
    for (const cut of [250, 800]) {
      const early = calculateIndicator(row, bars.slice(0, cut), '1m');
      early.traces.forEach((item, k) => {
        if (!/divergence/.test(item.label)) same(item.values, full.traces[k].values.slice(0, cut), `${row.id} ${item.label}`);
      });
    }
  }
});

test('offset moves plots and keeps the values pushed past the newest candle', () => {
  for (const row of catalog.filter((item) => item.parameters.offset !== undefined)) {
    const base = calculateIndicator(row, bars, '1m').traces[0];
    const later = calculateIndicator(row, bars, '1m', { inputs: { offset: 3 } }).traces[0];
    same(later.values, previous(base.values, 3), row.id);
    same(later.future.values, base.values.slice(-3), `${row.id} future`);
    const earlier = calculateIndicator(row, bars, '1m', { inputs: { offset: -3 } }).traces[0];
    same(earlier.values, each((i) => base.values[i + 3] ?? NaN), `${row.id} back`);
  }
});

test('calculation timeframe uses larger candles without looking ahead', () => {
  const five = [];
  for (let i = 0; i < N; i += 5) {
    const group = bars.slice(i, i + 5);
    five.push({
      t: group[0].t, open: group[0].open, close: group.at(-1).close, partial: false,
      high: Math.max(...group.map((b) => b.high)), low: Math.min(...group.map((b) => b.low)),
      volume: total(group.map((b) => b.volume)),
    });
  }
  for (const row of catalog.filter((item) => item.parameters.timeframe !== undefined)) {
    const larger = calculateIndicator(row, five, '5m');
    const waiting = calculateIndicator(row, bars, '1m', { inputs: { timeframe: '5m' } });
    const filled = calculateIndicator(row, bars, '1m', { inputs: { timeframe: '5m', wait_close: false } });
    larger.traces.forEach((item, k) => {
      if (item.guide) return;
      same(waiting.traces[k].values, each((i) => (i % 5 === 4 ? item.values[(i - 4) / 5] : NaN)), `${row.id} ${item.label}`);
      same(filled.traces[k].values.slice(0, N - 1),
        each((i) => item.values[Math.floor((i + 1) / 5) - 1] ?? NaN).slice(0, N - 1), `${row.id} ${item.label} filled`);
    });
  }
  const daily = run('sma', { timeframe: '1d', length: 2 });
  same(plot(daily, 'SMA'), each((i) => (i === 779 ? (close[389] + close[779]) / 2 : i === 1169 ? (close[779] + close[1169]) / 2 : NaN)), 'daily');
  assert.match(run('sma', { timeframe: '1d' }).warnings[0], /too few/);
  assert.match(run('sma', { timeframe: '1m' }, '5m', five).warnings[0], /not above the 5m chart/);
});

test('styles cover plots, fills and levels and never change the calculation', () => {
  const layer = run('bb');
  const [fill] = layer.fills;
  const styled = styleIndicator(layer, {
    'trace:BB': { type: 'histogram', priceLabel: true },
    [`fill:${fill.key}`]: { color: '#102030' },
  }, 4);
  assert.equal(styled.traces[0].type, 'histogram');
  assert.equal(styled.traces[0].priceLabel, true);
  assert.equal(styled.fills[0].color, '#10203014');
  assert.equal(styled.precision, 4);
  assert.equal(styleIndicator(layer, { [`fill:${fill.key}`]: { hidden: true } }).fills.length, 0);
  assert.equal(styled.traces[0].values, layer.traces[0].values);
  for (const row of catalog) {
    const plots = indicatorPlots(calculateIndicator(row, bars, '1m'));
    assert.ok(plots.length, row.id);
    assert.equal(new Set(plots.map((item) => item.key)).size, plots.length, `${row.id} style keys are unique`);
  }
});
