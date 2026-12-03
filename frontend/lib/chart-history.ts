import { dayKey, isCalendar, minMarketDate, zone, type Bar, type Interval, type Session } from './market.ts';

export type HistoryMetadata = {
  oldestStored?: number;
  coverageStart?: number;
};

export type HistoryWindow = { start: string; end: string; next?: string; previousSession?: true };

const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: zone, hourCycle: 'h23', hour: '2-digit', minute: '2-digit',
});

export function periodStart(day: string, interval: Interval) {
  const anchor = new Date(day + 'T00:00:00Z');
  if (interval === '1M') anchor.setUTCDate(1);
  if (interval === '1w') anchor.setUTCDate(anchor.getUTCDate() - (anchor.getUTCDay() + 6) % 7);
  return anchor.toISOString().slice(0, 10);
}

export function historyCursor(bar: Bar, interval: Interval) {
  const day = dayKey(bar.t);
  return isCalendar(interval) ? periodStart(day, interval) : day + 'T' + clock.format(bar.t);
}

// Bounds are half-open in the ATS API. Each page ends at the previous page's start.
export function olderWindow(session: Session, before: string): HistoryWindow | null {
  const calendar = isCalendar(session.interval);
  const ticks = session.interval === '2s';
  const day = before.slice(0, 10);
  const time = before.slice(11);
  const date = new Date(day + 'T00:00:00Z');
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(day) || !Number.isFinite(date.getTime()) ||
    date.toISOString().slice(0, 10) !== day ||
    day < minMarketDate || day > session.date ||
    (calendar ? before !== periodStart(day, session.interval) : !/^\d\d:[0-5]\d$/.test(time) ||
      time < '09:30' || time > '16:00' || before[10] !== 'T')
  ) return null;

  if (ticks && time > '09:30') {
    const [h, m] = time.split(':').map(Number);
    const start = day + 'T' + minuteClock(h * 60 + m - 1);
    return { start, end: before, next: start };
  }

  if (calendar) {
    if (session.interval === '1M') date.setUTCMonth(date.getUTCMonth() - 36);
    else date.setUTCDate(date.getUTCDate() - (session.interval === '1w' ? 7 * 52 * 3 : 365));
  } else {
    // Keep minute pages within get_bars' six-day synchronous fetch limit.
    date.setUTCDate(date.getUTCDate() - 5);
  }
  const earlier = date.toISOString().slice(0, 10);
  const firstDay = earlier < minMarketDate ? minMarketDate : earlier;
  const start = calendar ? firstDay : firstDay + 'T09:30';
  return start < before ? {
    start, end: before, next: earlier > minMarketDate ? start : undefined,
    ...(ticks ? { previousSession: true } : {}),
  } : null;
}

function minuteClock(minutes: number) {
  return [Math.floor(minutes / 60), minutes % 60].map((part) => String(part).padStart(2, '0')).join(':');
}

export function tickWindowAt(bar: Bar): HistoryWindow {
  const start = historyCursor(bar, '1m');
  const [h, m] = start.slice(11).split(':').map(Number);
  return { start, end: start.slice(0, 11) + minuteClock(h * 60 + m + 1), next: start };
}

export function prependBars(current: Bar[], older: Bar[]) {
  if (!current.length) return older;
  const existingStart = current[0].t;
  return [...older.filter((bar) => bar.t < existingStart), ...current];
}
