// Chart-indicator data model and the series math shared by every formula.
// Indicators themselves are rows in the Postgres `chart_indicators` table; nothing here names one.
import { dayKey, isCalendar, type Bar, type Interval } from '../market.ts';

export type InputType =
  | 'int' | 'float' | 'bool' | 'text' | 'select' | 'source' | 'color' | 'timeframe' | 'anchor';

export type InputField = {
  type?: InputType;
  label?: string;
  min?: number;
  max?: number;
  step?: number;
  options?: { label: string; value: string }[];
  /** Heading that collects related settings in the dialog. */
  group?: string;
  /** Enable this setting only while other settings hold one of the listed values. */
  when?: Record<string, (string | number | boolean)[]>;
  /** Show the value next to the indicator name on its chart chip. */
  summary?: boolean;
  help?: string;
  /** For a timeframe setting: the boolean parameter that means "wait for timeframe close". */
  wait?: string;
  /** A boolean parameter drawn as a checkbox in the same row, switching this setting on. */
  toggle?: string;
};

export type Study = {
  id: string;
  name: string;
  short: string;
  group: string;
  length?: number;
  multiplier?: number;
  defaultVisible?: boolean;
  color: string;
  formula: string;
  parameters?: Record<string, unknown>;
  inputs?: Record<string, InputField>;
  bounds?: [number, number];
};

export type Series = number[];
export type PlotWidth = 1 | 2 | 3 | 4;
export type PlotDash = 'solid' | 'dashed' | 'dotted';
export const plotTypes = [
  'line', 'stepline', 'area', 'histogram', 'columns', 'circles',
] as const;
export type PlotType = (typeof plotTypes)[number];

/** Points a positive plot offset pushes past the newest candle, oldest first. */
export type Future = { values: Series; colors?: string[] };

export type Trace = {
  key: string;
  label: string;
  values: Series;
  /** Default color. `colors`, when present, overrides it per candle ('' hides that point). */
  color: string;
  colors?: string[];
  type: PlotType;
  /** True where the segment leaving this candle must not be drawn (Pine's `linebr`). */
  breaks?: boolean[];
  /** A fixed reference line created with `hline()`. */
  guide?: boolean;
  /** Created with `display=display.none`: usable by `fill()` but never drawn or listed. */
  hidden?: boolean;
  histogramBase?: number;
  priceLabel?: boolean;
  width?: PlotWidth;
  dash?: PlotDash;
  future?: Future;
};

export type Fill = {
  key: string;
  label: string;
  upper: Series;
  lower: Series;
  color: string;
  colors?: string[];
  /** Connect across candles without a value. */
  fillGaps?: boolean;
  future?: { upper: Series; lower: Series };
};

export type Level = {
  key: string;
  label: string;
  price: number;
  color: string;
  dash: PlotDash;
  width?: PlotWidth;
  priceLabel?: boolean;
};

export type ProfileRange = 'visible' | 'all' | 'last';
export type Profile = {
  key: string;
  label: string;
  rows: number;
  /** When set, rows have this fixed price height and `rows` is ignored. */
  rowSize?: number;
  range: ProfileRange;
  lookback: number;
  volume: 'total' | 'updown' | 'delta';
  valueArea: number;
  width: number;
  placement: 'left' | 'right';
  showRows: boolean;
  showPoc: boolean;
  showValueArea: boolean;
  colors: { up: string; down: string; valueUp: string; valueDown: string; poc: string; edge: string };
};

export type LayerFormat = 'price' | 'volume' | 'percent';
export type Layer = {
  id: string;
  label: string;
  overlay: boolean;
  format?: LayerFormat;
  precision?: number;
  /** Name of a built-in chart element this layer takes the place of. */
  replaces?: string;
  traces: Trace[];
  fills?: Fill[];
  levels?: Level[];
  profile?: Profile;
  bounds?: [number, number];
  warnings?: string[];
};
export type Marker = { t: number; kind: 'buy' | 'sell' | 'exit'; label: string };

/** Event dates that can anchor a VWAP. Earnings are timestamps; the others are exchange dates. */
export type MarketEvents = { earnings: number[]; dividends: string[]; splits: string[] };

export const candleSources = [
  ['open', 'Open'], ['high', 'High'], ['low', 'Low'], ['close', 'Close'],
  ['hl2', '(H + L) / 2'], ['hlc3', '(H + L + C) / 3'], ['ohlc4', '(O + H + L + C) / 4'],
  ['hlcc4', '(H + L + C + C) / 4'], ['volume', 'Volume'],
] as const;

export function candleSource(bars: Bar[], name: string): Series {
  switch (name) {
    case 'open': case 'high': case 'low': case 'close': case 'volume':
      return bars.map((b) => b[name]);
    case 'hl2': return bars.map((b) => (b.high + b.low) / 2);
    case 'hlc3': return bars.map((b) => (b.high + b.low + b.close) / 3);
    case 'ohlc4': return bars.map((b) => (b.open + b.high + b.low + b.close) / 4);
    case 'hlcc4': return bars.map((b) => (b.high + b.low + 2 * b.close) / 4);
    default: throw new Error(`Unknown candle source "${name}".`);
  }
}

export function rolling(values: Series, n: number, reduce: (window: Series) => number): Series {
  return values.map((_, i) => {
    if (i < n - 1) return NaN;
    const window = values.slice(i + 1 - n, i + 1);
    return window.every(Number.isFinite) ? reduce(window) : NaN;
  });
}
export const sum = (values: Series) => values.reduce((a, b) => a + b, 0);
export const mean = (values: Series) => sum(values) / values.length;
export const sma = (values: Series, n: number) => rolling(values, n, mean);
/** Pine's `ta.ema` (seeded with the first value) and `ta.rma` (seeded with an SMA). */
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
export const wma = (values: Series, n: number) =>
  rolling(values, n, (w) => sum(w.map((x, i) => x * (i + 1))) / ((n * (n + 1)) / 2));
export const vwma = (values: Series, volume: Series, n: number) => {
  const weighted = sma(values.map((v, i) => v * volume[i]), n);
  const total = sma(volume, n);
  return weighted.map((v, i) => (total[i] > 0 ? v / total[i] : NaN));
};
export const movingAverages = [
  ['SMA', 'SMA'], ['EMA', 'EMA'], ['RMA', 'SMMA (RMA)'], ['WMA', 'WMA'], ['VWMA', 'VWMA'],
] as const;
export function movingAverage(values: Series, volume: Series, n: number, kind: string): Series {
  switch (kind) {
    case 'None': return values.map(() => NaN);
    case 'SMA': case 'SMA + Bollinger Bands': return sma(values, n);
    case 'EMA': return smooth(values, n);
    case 'RMA': return smooth(values, n, true);
    case 'WMA': return wma(values, n);
    case 'VWMA': return vwma(values, volume, n);
    default: throw new Error(`Unknown moving average type "${kind}".`);
  }
}
export const change = (v: Series, n = 1) => v.map((x, i) => x - (v[i - n] ?? NaN));
export const stdev = (v: Series, n: number) =>
  rolling(v, n, (w) => {
    const avg = mean(w);
    return Math.sqrt(mean(w.map((x) => (x - avg) ** 2)));
  });
export const meanDeviation = (v: Series, n: number) =>
  rolling(v, n, (w) => {
    const avg = mean(w);
    return mean(w.map((x) => Math.abs(x - avg)));
  });
/** With `handleNa` false the first candle has no true range, as in Pine's `ta.tr`. */
export const trueRange = (bars: Bar[], handleNa = true) =>
  bars.map((b, i) => {
    if (!i) return handleNa ? b.high - b.low : NaN;
    const previous = bars[i - 1].close;
    return Math.max(b.high - b.low, Math.abs(b.high - previous), Math.abs(b.low - previous));
  });
export function rsi(values: Series, n: number): Series {
  const delta = change(values);
  const up = smooth(delta.map((v) => Math.max(v, 0)), n, true);
  const down = smooth(delta.map((v) => Math.max(-v, 0)), n, true);
  return up.map((v, i) => (down[i] === 0 ? 100 : (100 * v) / (v + down[i])));
}

/** Offset (zero or negative) from each candle back to the extreme of the last `n`. */
function barsToExtreme(values: Series, n: number, better: (a: number, b: number) => boolean) {
  return values.map((_, i) => {
    if (i < n - 1) return NaN;
    let at = i;
    for (let j = i - 1; j > i - n; j--) if (better(values[j], values[at])) at = j;
    return at - i;
  });
}
export const highestBars = (v: Series, n: number) => barsToExtreme(v, n, (a, b) => a > b);
export const lowestBars = (v: Series, n: number) => barsToExtreme(v, n, (a, b) => a < b);

/** Value of a pivot, reported on the candle that confirms it, `right` candles later. */
export function pivots(values: Series, left: number, right: number, high: boolean): Series {
  const beats = (a: number, b: number) => (high ? a > b : a < b);
  return values.map((_, i) => {
    const at = i - right;
    if (at - left < 0 || !Number.isFinite(values[at])) return NaN;
    for (let j = at - left; j < at; j++) {
      if (!Number.isFinite(values[j]) || beats(values[j], values[at])) return NaN;
    }
    for (let j = at + 1; j <= i; j++) if (!beats(values[at], values[j])) return NaN;
    return values[at];
  });
}
export function barsSince(condition: boolean[]): Series {
  let last = -1;
  return condition.map((hit, i) => {
    if (hit) last = i;
    return last < 0 ? NaN : i - last;
  });
}
export function valueWhen(condition: boolean[], source: Series, occurrence: number): Series {
  const seen: number[] = [];
  return condition.map((hit, i) => {
    if (hit) seen.push(source[i]);
    return seen[seen.length - 1 - occurrence] ?? NaN;
  });
}

/** Pine's `ta.dmi`: +DI, -DI and ADX. */
export function dmi(bars: Bar[], diLength: number, adxSmoothing: number): [Series, Series, Series] {
  const range = smooth(trueRange(bars, false), diLength, true);
  const movement = (wantUp: boolean) => bars.map((bar, i) => {
    if (!i) return NaN;
    const up = bar.high - bars[i - 1].high;
    const down = bars[i - 1].low - bar.low;
    const [mine, other] = wantUp ? [up, down] : [down, up];
    return mine > other && mine > 0 ? mine : 0;
  });
  const directional = (wantUp: boolean) => {
    let held = NaN;
    return smooth(movement(wantUp), diLength, true).map((v, i) => {
      const next = (100 * v) / range[i];
      if (Number.isFinite(next)) held = next;
      return held;
    });
  };
  const plus = directional(true);
  const minus = directional(false);
  const dx = plus.map((p, i) => Math.abs(p - minus[i]) / (p + minus[i] || 1));
  return [plus, minus, smooth(dx, adxSmoothing, true).map((v) => 100 * v)];
}

/** Pine's `ta.supertrend`: the trailing band and its direction (-1 uptrend, 1 downtrend). */
export function supertrend(bars: Bar[], factor: number, atrLength: number): [Series, Series] {
  const atr = smooth(trueRange(bars), atrLength, true);
  const line: Series = [], direction: Series = [];
  let upper = 0, lower = 0, trend = NaN;
  bars.forEach((bar, i) => {
    if (!Number.isFinite(atr[i])) {
      line.push(NaN);
      direction.push(NaN);
      return;
    }
    const middle = (bar.high + bar.low) / 2;
    const previousClose = bars[i - 1]?.close ?? NaN;
    const previousUpper = upper, previousLower = lower;
    const basicUpper = middle + factor * atr[i];
    const basicLower = middle - factor * atr[i];
    const first = !Number.isFinite(atr[i - 1] ?? NaN);
    upper = first || basicUpper < previousUpper || previousClose > previousUpper ? basicUpper : previousUpper;
    lower = first || basicLower > previousLower || previousClose < previousLower ? basicLower : previousLower;
    if (first) trend = 1;
    else if (trend === 1) trend = bar.close > upper ? -1 : 1;
    else trend = bar.close < lower ? 1 : -1;
    line.push(trend === -1 ? lower : upper);
    direction.push(trend);
  });
  return [line, direction];
}

/** Cumulative VWAP of the loaded candles, restarting each intraday session (Pine's `ta.vwap`). */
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

export const calendarAnchors = ['Session', 'Week', 'Month', 'Quarter', 'Year', 'Decade', 'Century'] as const;
export const eventAnchors = { Earnings: 'earnings', Dividends: 'dividends', Splits: 'splits' } as const;
export const isEventAnchor = (anchor: unknown): anchor is keyof typeof eventAnchors =>
  typeof anchor === 'string' && Object.hasOwn(eventAnchors, anchor);

function calendarPeriod(date: string, anchor: string) {
  const [year, month] = date.split('-').map(Number);
  switch (anchor) {
    case 'Session': return date;
    case 'Week': {
      const monday = new Date(`${date}T00:00:00Z`);
      monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
      return monday.toISOString().slice(0, 10);
    }
    case 'Month': return date.slice(0, 7);
    case 'Quarter': return `${year}-${Math.floor((month - 1) / 3)}`;
    case 'Year': return String(year);
    case 'Decade': return String(Math.floor(year / 10));
    case 'Century': return String(Math.floor(year / 100));
    default: throw new Error(`Unknown VWAP anchor "${anchor}".`);
  }
}

/** Number of events that have happened by each candle; 0 means no anchor is known yet. */
function eventPeriods(bars: Bar[], anchor: keyof typeof eventAnchors, events: MarketEvents) {
  return bars.map((bar) => {
    const end = bar.endT ?? bar.t;
    if (anchor === 'Earnings') return events.earnings.filter((t) => t <= end).length;
    const date = dayKey(end);
    return events[eventAnchors[anchor]].filter((day) => day <= date).length;
  });
}

export function anchoredVwapStats(
  bars: Bar[], source: Series, anchor: string, events?: MarketEvents,
): [Series, Series] {
  const keys: (string | number | undefined)[] = isEventAnchor(anchor)
    ? events ? eventPeriods(bars, anchor, events).map((n) => n || undefined) : bars.map(() => undefined)
    : bars.map((bar) => calendarPeriod(dayKey(bar.t), anchor));
  let period: string | number | undefined, qty = 0, average = 0, variance = 0;
  const means: Series = [], deviations: Series = [];
  bars.forEach((bar, i) => {
    if (period !== keys[i]) { period = keys[i]; qty = average = variance = 0; }
    if (period !== undefined && bar.volume > 0 && Number.isFinite(source[i])) {
      const nextQty = qty + bar.volume;
      const delta = source[i] - average;
      average += delta * bar.volume / nextQty;
      variance += bar.volume * delta * (source[i] - average);
      qty = nextQty;
    }
    means.push(qty > 0 ? average : NaN);
    deviations.push(qty > 0 ? Math.sqrt(Math.max(0, variance / qty)) : NaN);
  });
  return [means, deviations];
}

export function macd(values: Series, fast: number, slow: number, signalLength: number) {
  const slowEMA = smooth(values, slow);
  const line = smooth(values, fast).map((v, i) => v - slowEMA[i]);
  const signal = smooth(line, signalLength);
  return [line, signal, line.map((v, i) => v - signal[i])];
}
