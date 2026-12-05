// "Calculation timeframe": run an indicator on larger candles built from the loaded ones,
// then place its output back on the chart without looking ahead.
import { dayKey, isCalendar, seconds, zone, type Bar, type Interval } from '../market.ts';
import type { Layer, Trace } from './studies.ts';

const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: zone, hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: '2-digit',
});
const open = 9.5 * 3600, close = 16 * 3600;
function secondOfDay(t: number) {
  const [h, m, s] = clock.format(t).split(':').map(Number);
  return h * 3600 + m * 60 + s;
}
function calendarKey(date: string, interval: Interval) {
  if (interval === '1d') return date;
  if (interval === '1M') return date.slice(0, 7);
  const monday = new Date(`${date}T12:00:00Z`);
  monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
  return monday.toISOString().slice(0, 10);
}

export function resample(bars: Bar[], from: Interval, to: Interval) {
  const result: Bar[] = [];
  const owner: number[] = [];
  const origins = new Map<string, number>();
  let previous = '';
  for (const bar of bars) {
    const day = dayKey(bar.t);
    let key: string, start = bar.t;
    if (isCalendar(to)) key = calendarKey(day, to);
    else {
      // Intraday candles are anchored to the 09:30 session open.
      let origin = origins.get(day);
      if (origin === undefined) {
        origin = Math.floor(bar.t / 1000) * 1000 - (secondOfDay(bar.t) - open) * 1000;
        origins.set(day, origin);
      }
      const width = seconds[to] * 1000;
      start = origin + Math.floor((bar.t - origin) / width) * width;
      key = String(start);
    }
    const bucket = result[result.length - 1];
    if (key !== previous || !bucket) {
      result.push({ ...bar, t: start, endT: bar.endT ?? bar.t });
      previous = key;
    } else {
      bucket.endT = bar.endT ?? bar.t;
      bucket.high = Math.max(bucket.high, bar.high);
      bucket.low = Math.min(bucket.low, bar.low);
      bucket.close = bar.close;
      bucket.volume += bar.volume;
      bucket.partial ||= bar.partial;
    }
    owner.push(result.length - 1);
  }
  const last = bars.at(-1), bucket = result.at(-1);
  let lastClosed = false;
  if (last && bucket) {
    const end = isCalendar(from) ? close : secondOfDay(last.t) + seconds[from];
    if (!isCalendar(to)) lastClosed = last.t + seconds[from] * 1000 >= bucket.t + seconds[to] * 1000 || end >= close;
    else if (to === '1d') lastClosed = end >= close;
    else if (to === '1w') lastClosed = end >= close && new Date(`${dayKey(last.t)}T12:00:00Z`).getUTCDay() === 5;
  }
  return { bars: result, owner, lastClosed };
}

/** For each chart candle, which larger candle's value it shows (-1 for none). */
function placement(owner: number[], lastClosed: boolean, waitForClose: boolean) {
  const final = owner.at(-1);
  return owner.map((bucket, i) => {
    const closes = owner[i + 1] !== bucket && (bucket !== final || lastClosed);
    if (closes) return bucket;
    if (waitForClose) return -1;
    // Until a candle closes, show the last closed one; only the newest candle shows the developing value.
    return i === owner.length - 1 ? bucket : bucket - 1;
  });
}

export function projectLayer(layer: Layer, owner: number[], lastClosed: boolean, waitForClose: boolean): Layer {
  const map = placement(owner, lastClosed, waitForClose);
  const pick = <T>(values: T[], missing: T) => map.map((k) => (k < 0 ? missing : values[k]));
  const constant = (values: number[]) => owner.map(() => values[0] ?? NaN);
  const guides = new Set(layer.traces.filter((trace) => trace.guide).map((trace) => trace.values));
  const spread = (values: number[]) => (guides.has(values) ? constant(values) : pick(values, NaN));
  return {
    ...layer,
    traces: layer.traces.map((trace): Trace => ({
      ...trace,
      values: spread(trace.values),
      colors: trace.colors && pick(trace.colors, ''),
      breaks: trace.breaks && map.map((k, i) => k >= 0 && trace.breaks![k] && map[i + 1] !== k),
      future: undefined,
    })),
    fills: layer.fills?.map((fill) => ({
      ...fill,
      upper: spread(fill.upper),
      lower: spread(fill.lower),
      colors: fill.colors && pick(fill.colors, ''),
      fillGaps: waitForClose || fill.fillGaps,
      future: undefined,
    })),
  };
}
