import { dayKey, seconds, zone, type Bar, type Interval } from './market.ts';

// Intraday buckets are anchored to the regular session open, including 15-minute bars.
export function aggregate(rows: Bar[], width: number, origin: number, expected?: number): Bar[] {
  const buckets = new Map<number, { bar: Bar; count: number }>();
  for (const row of rows) {
    const t = origin + Math.floor((row.t - origin) / width) * width;
    const entry = buckets.get(t);
    if (!entry) {
      buckets.set(t, { bar: { ...row, t }, count: 1 });
      continue;
    }
    entry.bar.high = Math.max(entry.bar.high, row.high);
    entry.bar.low = Math.min(entry.bar.low, row.low);
    entry.bar.close = row.close;
    entry.bar.volume += row.volume;
    entry.bar.partial ||= row.partial;
    entry.count++;
  }
  return Array.from(buckets.values(), ({ bar, count }) => ({
    ...bar,
    partial: bar.partial || (expected !== undefined && count !== expected),
  }));
}

export function calendarBars(rows: Bar[], interval: '1w' | '1M'): Bar[] {
  const result: Bar[] = [];
  let previous = '';
  for (const row of rows) {
    const date = new Date(dayKey(row.t) + 'T12:00Z');
    if (interval === '1M') date.setUTCDate(1);
    else date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
    const key = date.toISOString().slice(0, 10);
    if (key !== previous) result.push({ ...row, endT: row.t });
    else {
      const bucket = result[result.length - 1];
      bucket.endT = row.t;
      bucket.high = Math.max(bucket.high, row.high);
      bucket.low = Math.min(bucket.low, row.low);
      bucket.close = row.close;
      bucket.volume += row.volume;
      bucket.partial ||= row.partial;
    }
    previous = key;
  }
  return result;
}

const sessionClock = new Intl.DateTimeFormat('en-GB', {
  timeZone: zone, hourCycle: 'h23', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

export function aggregateSessions(rows: Bar[], interval: Interval) {
  const days = new Map<string, Bar[]>();
  for (const row of rows) {
    const day = dayKey(row.t);
    const session = days.get(day);
    if (session) session.push(row);
    else days.set(day, [row]);
  }
  return [...days.values()].flatMap((session) => {
    const first = session[0].t;
    const [h, m, s] = sessionClock.format(first).split(':').map(Number);
    const origin = Math.floor(first / 1000) * 1000 - ((h * 60 + m - 570) * 60 + s) * 1000;
    return aggregate(session, seconds[interval] * 1000, origin, interval === '2s' ? undefined : seconds[interval] / 60);
  });
}
