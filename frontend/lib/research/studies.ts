import { dayKey, isCalendar, type Bar, type Interval } from '../market.ts';

export type Study = {
  id: string;
  name: string;
  short: string;
  group: string;
  study: string;
  length?: number;
  multiplier?: number;
  defaultVisible?: boolean;
  color: string;
};
export type Series = number[];
export type Trace = {
  label: string;
  values: Series;
  color: string;
  histogram?: boolean;
  style?: 'dots';
  colors?: (string | undefined)[];
};
export type Layer = {
  id: string;
  label: string;
  overlay: boolean;
  traces: Trace[];
  profile?: { color: string; bins: { low: number; high: number; volume: number }[] };
  bounds?: [number, number];
  levels?: { label: string; price: number; color: string; dotted?: boolean }[];
  zone?: ({ upper: number; lower: number; direction: 1 | -1 } | null)[];
};
export type Marker = { t: number; kind: 'buy' | 'sell' | 'exit'; label: string };

export function rolling(
  values: Series,
  n: number,
  reduce: (window: Series) => number,
): Series {
  return values.map((_, i) => {
    if (i < n - 1) return NaN;
    const window = values.slice(i + 1 - n, i + 1);
    return window.every(Number.isFinite) ? reduce(window) : NaN;
  });
}
export const sum = (values: Series) => values.reduce((a, b) => a + b, 0);
export const mean = (values: Series) => sum(values) / values.length;
export const sma = (values: Series, n: number) => rolling(values, n, mean);
export function smooth(values: Series, n: number, wilder = false): Series {
  let value = NaN,
    total = 0,
    count = 0;
  const alpha = wilder ? 1 / n : 2 / (n + 1);
  return values.map((current) => {
    if (!Number.isFinite(current)) return NaN;
    if (!Number.isFinite(value)) {
      total += current;
      count++;
      if (!wilder || count === n) value = total / count;
    } else value += alpha * (current - value);
    return value;
  });
}
export const change = (v: Series, n = 1) => v.map((x, i) => x - (v[i - n] ?? NaN));
export const stdev = (v: Series, n: number) =>
  rolling(v, n, (w) => {
    const avg = mean(w);
    return Math.sqrt(mean(w.map((x) => (x - avg) ** 2)));
  });
export const trueRange = (bars: Bar[]) =>
  bars.map((b, i) =>
    Math.max(
      b.high - b.low,
      i ? Math.abs(b.high - bars[i - 1].close) : 0,
      i ? Math.abs(b.low - bars[i - 1].close) : 0,
    ),
  );
export const vwma = (values: Series, bars: Bar[], n: number) => {
  const weighted = sma(
    values.map((v, i) => v * bars[i].volume),
    n,
  );
  const volume = sma(
    bars.map((b) => b.volume),
    n,
  );
  return weighted.map((v, i) => (volume[i] > 0 ? v / volume[i] : NaN));
};
export function rsi(values: Series, n: number): Series {
  const delta = change(values);
  const up = smooth(
    delta.map((v) => Math.max(0, v)),
    n,
    true,
  );
  const down = smooth(
    delta.map((v) => Math.max(0, -v)),
    n,
    true,
  );
  return up.map((v, i) => (v === 0 && down[i] === 0 ? 50 : (100 * v) / (v + down[i])));
}
export function vwap(bars: Bar[], interval: Interval, source: Series) {
  let day = '',
    qty = 0,
    total = 0;
  return bars.map((b, i) => {
    if (!isCalendar(interval)) {
      const next = dayKey(b.t);
      if (day !== next) {
        day = next;
        qty = total = 0;
      }
    }
    total += source[i] * b.volume;
    qty += b.volume;
    return qty ? total / qty : NaN;
  });
}
export function macd(values: Series, fast: number, slow: number, signalLength: number) {
  const slowEMA = smooth(values, slow);
  const line = smooth(values, fast).map((v, i) => v - slowEMA[i]);
  const signal = smooth(line, signalLength);
  return [line, signal, line.map((v, i) => v - signal[i])];
}

export function buildStudy(study: Study, bars: Bar[], interval: Interval): Layer {
  const c = bars.map((b) => b.close),
    h = bars.map((b) => b.high),
    l = bars.map((b) => b.low);
  const mixed = bars.map((b) => (b.high + b.low + b.close) / 3);
  const vol = bars.map((b) => b.volume),
    n = study.length ?? 20;
  const layer: Layer = { id: study.id, label: study.short, overlay: false, traces: [] };
  function add(values: Series, label = study.short, color = study.color, histogram = false) {
    layer.traces.push({ label, values, color, histogram });
  }
  function overlay(values: Series) {
    layer.overlay = true;
    add(values);
  }
  const high = () => rolling(h, n, (v) => Math.max(...v));
  const low = () => rolling(l, n, (v) => Math.min(...v));
  switch (study.study) {
    case 'sma':
      overlay(sma(c, n));
      break;
    case 'sma-high':
    case 'sma-low': {
      const values = sma(study.study === 'sma-high' ? h : l, n);
      overlay(values);
      layer.traces[0].colors = values.map((value, i) => (
        value > values[i - 1] ? '#00ff13' : value < values[i - 1] ? '#ff0000' : study.color
      ));
      break;
    }
    case 'ema':
      overlay(smooth(c, n));
      break;
    case 'wma':
      overlay(rolling(c, n, (v) => sum(v.map((x, i) => x * (i + 1))) / ((n * (n + 1)) / 2)));
      break;
    case 'vwma':
      overlay(vwma(c, bars, n));
      break;
    case 'vwap':
      overlay(vwap(bars, interval, mixed));
      layer.label = 'VWAP (loaded bars)';
      break;
    case 'rsi':
      add(rsi(c, n));
      layer.bounds = [0, 100];
      break;
    case 'atr':
      add(smooth(trueRange(bars), n, true));
      break;
    case 'volume':
      add(vol, study.short, study.color, true);
      break;
    case 'roc':
      add(c.map((v, i) => 100 * (v / c[i - n] - 1)));
      break;
    case 'obv': {
      let total = 0;
      add(c.map((v, i) => (total += i ? Math.sign(v - c[i - 1]) * vol[i] : 0)));
      break;
    }
    case 'macd': {
      const [line, signal, histogram] = macd(c, 12, 26, 9);
      add(histogram, 'Histogram', '#617ea6', true);
      add(line);
      add(signal, 'Signal', '#bd403f');
      break;
    }
    case 'bb': {
      const mid = sma(c, n),
        dev = stdev(c, n);
      overlay(mid);
      add(
        mid.map((v, i) => v + 2 * dev[i]),
        'Upper',
        '#7d52bd',
      );
      add(
        mid.map((v, i) => v - 2 * dev[i]),
        'Lower',
        '#087d70',
      );
      break;
    }
    case 'donchian': {
      const hi = high(),
        lo = low();
      overlay(hi.map((v, i) => (v + lo[i]) / 2));
      add(hi, 'Upper', '#345dd5');
      add(lo, 'Lower', '#087d70');
      break;
    }
    case 'stoch': {
      const hi = high(),
        lo = low();
      const k = c.map((v, i) => (hi[i] > lo[i] ? (100 * (v - lo[i])) / (hi[i] - lo[i]) : NaN));
      add(k, '%K');
      add(sma(k, 3), '%D', '#a6531d');
      layer.bounds = [0, 100];
      break;
    }
    case 'adx': {
      const up = change(h),
        down = change(l).map((v) => -v),
        atr = smooth(trueRange(bars), n, true);
      const p = smooth(
        up.map((v, i) => (i ? (v > down[i] && v > 0 ? v : 0) : NaN)),
        n,
        true,
      );
      const m = smooth(
        down.map((v, i) => (i ? (v > up[i] && v > 0 ? v : 0) : NaN)),
        n,
        true,
      );
      const plus = p.map((v, i) => (atr[i] === 0 ? 0 : (100 * v) / atr[i]));
      const minus = m.map((v, i) => (atr[i] === 0 ? 0 : (100 * v) / atr[i]));
      add(
        smooth(
          plus.map((v, i) =>
            v + minus[i] === 0 ? 0 : (100 * Math.abs(v - minus[i])) / (v + minus[i]),
          ),
          n,
          true,
        ),
      );
      add(plus, '+DI', '#087d70');
      add(minus, '−DI', '#bd403f');
      layer.bounds = [0, 100];
      break;
    }
    case 'cci': {
      const avg = sma(mixed, n);
      const deviation = rolling(mixed, n, (w) => {
        const mid = mean(w);
        return mean(w.map((v) => Math.abs(v - mid)));
      });
      add(
        mixed.map((v, i) => (deviation[i] === 0 ? 0 : (v - avg[i]) / (0.015 * deviation[i]))),
      );
      break;
    }
    case 'mfi': {
      const delta = change(mixed);
      const pos = sma(
        mixed.map((v, i) => (i ? (delta[i] > 0 ? v * vol[i] : 0) : NaN)),
        n,
      );
      const neg = sma(
        mixed.map((v, i) => (i ? (delta[i] < 0 ? v * vol[i] : 0) : NaN)),
        n,
      );
      add(pos.map((v, i) => (v === 0 && neg[i] === 0 ? 50 : (100 * v) / (v + neg[i]))));
      layer.bounds = [0, 100];
      break;
    }
    case 'fib': {
      layer.overlay = true;
      const hi = Math.max(...h.slice(-n)),
        lo = Math.min(...l.slice(-n));
      const start = Math.max(0, bars.length - n);
      const hiAt = h.lastIndexOf(hi),
        loAt = l.lastIndexOf(lo);
      const startPrice = hiAt > loAt ? hi : lo,
        endPrice = hiAt > loAt ? lo : hi;
      for (const [i, ratio] of [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].entries())
        add(
          c.map((_, at) => (at >= start ? startPrice + (endPrice - startPrice) * ratio : NaN)),
          `${Number((ratio * 100).toFixed(1))}%`,
          [study.color, '#3467a7', '#0f796d', '#6a4eb1'][i % 4],
        );
      break;
    }
    case 'support-resistance':
      layer.overlay = true;
      if (bars.length) layer.levels = [
        { label: 'Support', price: Math.min(...l.slice(-n)), color: '#27cc18' },
        { label: 'Resistance', price: Math.max(...h.slice(-n)), color: '#ff0000' },
      ];
      break;
    case 'fibonacci-levels': {
      layer.overlay = true;
      if (!bars.length) break;
      const high = h.reduce((max, value) => Math.max(max, value));
      const low = l.reduce((min, value) => Math.min(min, value));
      layer.levels = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].map((ratio) => ({
        label: `Fib ${Number((ratio * 100).toFixed(1))}%`, price: high - (high - low) * ratio,
        color: study.color, dotted: true,
      }));
      break;
    }
    case 'profile': {
      layer.overlay = true;
      if (!bars.length) break;
      const lo = l.reduce((a, b) => Math.min(a, b)),
        hi = h.reduce((a, b) => Math.max(a, b));
      const step = Math.max((hi - lo) / n, 0.000001);
      const bins = Array.from({ length: n }, (_, i) => ({
        low: lo + i * step,
        high: lo + (i + 1) * step,
        volume: 0,
      }));
      for (const b of bars) {
        if (b.high === b.low)
          bins[Math.max(0, Math.min(n - 1, Math.floor((b.low - lo) / step)))].volume +=
            b.volume;
        else
          for (const bin of bins)
            bin.volume +=
              (b.volume * Math.max(0, Math.min(b.high, bin.high) - Math.max(b.low, bin.low))) /
              (b.high - b.low);
      }
      layer.profile = { color: study.color, bins };
      break;
    }
    case 'supertrend': {
      const atr = smooth(trueRange(bars), n, true);
      const multiplier = study.multiplier ?? 3;
      const zone: NonNullable<Layer['zone']> = [];
      let upper = Infinity;
      let lower = -Infinity;
      let direction: 1 | -1 = 1;
      overlay(bars.map((bar, i) => {
        if (!Number.isFinite(atr[i])) {
          zone.push(null);
          return NaN;
        }
        const mid = (bar.high + bar.low) / 2;
        const nextUpper = mid + multiplier * atr[i];
        const nextLower = mid - multiplier * atr[i];
        const previous = c[i - 1];
        upper = nextUpper < upper || previous > upper ? nextUpper : upper;
        lower = nextLower > lower || previous < lower ? nextLower : lower;
        if (zone[i - 1]) {
          if (bar.close > upper) direction = 1;
          else if (bar.close < lower) direction = -1;
        }
        const value = direction === 1 ? lower : upper;
        zone.push({ upper: value + atr[i] / 2, lower: value - atr[i] / 2, direction });
        return value;
      }));
      layer.label = `${study.short} (${n}, ${multiplier})`;
      layer.zone = zone;
      break;
    }
  }
  return layer;
}
