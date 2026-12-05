import type { HistoryMetadata } from '../../lib/chart-history.ts';
import type { UTCTimestamp } from 'lightweight-charts';
import type { Layer } from '../../lib/research/studies.ts';
import { dayKey, isCalendar, seconds, type Bar, type Interval } from '../../lib/market.ts';

export const bull = '#27cc18';
export const bear = '#ff0000';
export const upTrend = '#089981';
export const downTrend = '#f23645';

export type ChartFill = { t: number; price: number };
export type ChartTrade = {
  id: string;
  side: 1 | -1;
  entry: ChartFill;
  exit: ChartFill;
  stop?: number;
  target?: number;
  outcome?: 'stop' | 'target';
};
export type ChartPreview = { t: number; entry: number; stop?: number; target?: number };
export type ChartBoundary = { t: number; label?: string };
export type History = HistoryMetadata & {
  state: 'idle' | 'loading' | 'error' | 'complete';
  loadOlder: () => void;
};
export const chartTime = (ms: number) => Math.floor(ms / 1000) as UTCTimestamp;

export function lowerBound<T>(values: readonly T[], goal: number, key: (value: T) => number = Number) {
  let left = 0;
  let right = values.length;
  while (left < right) {
    const middle = (left + right) >>> 1;
    if (key(values[middle]) < goal) left = middle + 1;
    else right = middle;
  }
  return left;
}

export function chartTimeline(bars: Bar[], interval: Interval) {
  const times: UTCTimestamp[] = [];
  const indexByTime = new Map<number, number>();
  const calendar = isCalendar(interval);
  const step = seconds[interval];
  const boundaries: ChartBoundary[] = [];
  let previousDay: string | undefined;
  for (const [index, bar] of bars.entries()) {
    const time = chartTime(bar.t);
    if (!calendar) {
      const day = dayKey(bar.t);
      if (day === previousDay) {
        // Preserve gaps within trading sessions as whitespace on the shared time scale.
        for (let gap = times[times.length - 1] + step; gap < time; gap += step) {
          times.push(chartTime(gap * 1000));
        }
      } else if (previousDay !== undefined) {
        boundaries.push({ t: bar.t });
      }
      previousDay = day;
    }
    times.push(time);
    indexByTime.set(time, index);
  }
  return { times, indexByTime, boundaries };
}

/** Estimated times for points an offset places after the newest candle. */
export function futureTimes(bars: Bar[], interval: Interval, count: number) {
  const date = new Date(bars.at(-1)?.t ?? 0);
  return Array.from({ length: bars.length ? count : 0 }, () => {
    if (interval === '1M') date.setUTCMonth(date.getUTCMonth() + 1);
    else if (interval === '1w') date.setUTCDate(date.getUTCDate() + 7);
    else if (interval === '1d') {
      do date.setUTCDate(date.getUTCDate() + 1); while (date.getUTCDay() % 6 === 0);
    } else date.setTime(date.getTime() + seconds[interval] * 1000);
    return date.getTime();
  });
}

/** Aligns a layer calculated on the opening candles with candles loaded before them. */
export function padLayer(layer: Layer, earlier: number): Layer {
  if (earlier <= 0) return layer;
  const pad = <T>(values: T[], missing: T) => [...new Array<T>(earlier).fill(missing), ...values];
  return {
    ...layer,
    traces: layer.traces.map((trace) => ({
      ...trace,
      values: pad(trace.values, trace.guide ? trace.values[0] : NaN),
      colors: trace.colors && pad(trace.colors, ''),
      breaks: trace.breaks && pad(trace.breaks, false),
    })),
    fills: layer.fills?.map((fill) => ({
      ...fill,
      upper: pad(fill.upper, NaN),
      lower: pad(fill.lower, NaN),
      colors: fill.colors && pad(fill.colors, ''),
    })),
  };
}

export function tradeLevels(trade: ChartTrade, bars: Bar[], interval: Interval, includeExit: boolean) {
  const from = trade.entry.t;
  const to = trade.exit.t > from
    ? trade.exit.t
    : bars[lowerBound(bars, from + 1, (bar) => bar.t)]?.t ?? from + seconds[interval] * 1000;
  return [
    { label: 'Entry', price: trade.entry.price, color: '#60a5fa' },
    { label: 'Stop', price: trade.stop, color: bear },
    { label: 'Target', price: trade.target, color: bull },
    ...(includeExit ? [{ label: 'Exit', price: trade.exit.price, color: '#f59e0b' }] : []),
  ].flatMap(({ price, ...level }) => price === undefined ? [] : [{ ...level, price, from, to }]);
}
