export const intervals = ['2s', '1m', '2m', '5m', '15m', '30m', '1h', '1d', '1w', '1M'] as const;
export type Interval = (typeof intervals)[number];
export type Session = {
  symbol: string;
  date: string;
  time: string;
  interval: Interval;
  from?: string;
  span?: 'day';
};
export type Bar = {
  t: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  partial: boolean;
  endT?: number;
};
export type Source = {
  provider: string;
  feed: string;
  quality_grade: string;
  fetched_at: string;
  served_from: string;
  is_fallback: boolean;
};
export type ChartData = {
  bars: Bar[];
  name: string;
  exchange: string;
  currency: string;
  status: string;
  sources: Source[];
  warnings: string[];
  error?: string;
  jobs?: number[];
  unresolved?: boolean;
};
export const instruments = [
  ['AAPL', 'Apple', 'ap'],
  ['NVDA', 'NVIDIA', 'nv'],
  ['MSFT', 'Microsoft', 'ms'],
  ['TSLA', 'Tesla', 'ts'],
  ['AMZN', 'Amazon', 'am'],
  ['SPY', 'SPDR S&P 500 ETF', 'sp'],
] as const;
export const seconds: Record<Interval, number> = {
  '2s': 2,
  '1m': 60,
  '2m': 120,
  '5m': 300,
  '15m': 900,
  '30m': 1800,
  '1h': 3600,
  '1d': 86400,
  '1w': 604800,
  '1M': 2592000,
};
export const zone = 'America/New_York';
export const minMarketDate = '2016-01-01';
export const price = (n: number) =>
  n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const volume = (n: number) =>
  Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 2 }).format(n);
export const dateLabel = (date: string) =>
  new Date(date + 'T12:00Z').toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  });
export const isCalendar = (interval: Interval) => ['1d', '1w', '1M'].includes(interval);
export function strategySession(s: Session, date = s.date): Session {
  return isCalendar(s.interval) ? { symbol: s.symbol, date, interval: '5m', time: '09:30' } : s;
}
export const dayKey = (t: number) => new Date(t).toLocaleDateString('en-CA', { timeZone: zone });
export const ranges = ['1D', '1W', '1M', '3M', '1Y', '5Y', '10Y'] as const;
export type Range = (typeof ranges)[number];
export function rangeStart(end: string, range: Range) {
  const date = new Date(end + 'T12:00Z');
  if (range === '1W') date.setUTCDate(date.getUTCDate() - 6);
  else if (range !== '1D') {
    const months = range.endsWith('Y') ? parseInt(range) * 12 : parseInt(range);
    const day = date.getUTCDate();
    date.setUTCDate(1);
    date.setUTCMonth(date.getUTCMonth() - months);
    const monthEnd = new Date(
      Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0),
    ).getUTCDate();
    date.setUTCDate(Math.min(day, monthEnd));
  }
  const result = date.toISOString().slice(0, 10);
  return result < minMarketDate ? minMarketDate : result;
}
export const historyStart = (s: Session) => s.from ?? rangeStart(s.date, s.interval === '1M' ? '10Y' : s.interval === '1w' ? '5Y' : '3M');
export const trend = (bar: Bar) =>
  bar.close > bar.open ? 'Up' : bar.close < bar.open ? 'Down' : 'Flat';
export function timeLabel(t: number, interval: Interval) {
  return new Date(t).toLocaleString(
    'en-US',
    isCalendar(interval)
      ? { timeZone: zone, month: 'short', day: 'numeric', year: 'numeric' }
      : {
          timeZone: zone,
          hourCycle: 'h23',
          hour: '2-digit',
          minute: '2-digit',
          ...(interval === '2s' ? { second: '2-digit' } : {}),
        },
  );
}
export function defaultSession(now = new Date()): Session {
  const day = new Date(now.toLocaleDateString('en-CA', { timeZone: zone }) + 'T12:00:00Z');
  const hour = Number(
    now.toLocaleString('en-US', { timeZone: zone, hour: '2-digit', hourCycle: 'h23' }),
  );
  if (hour < 11) day.setUTCDate(day.getUTCDate() - 1);
  while ([0, 6].includes(day.getUTCDay())) day.setUTCDate(day.getUTCDate() - 1);
  return { symbol: 'AAPL', date: day.toISOString().slice(0, 10), time: '09:30', interval: '1m' };
}
export function parseSession(params: URLSearchParams): Session | null {
  const defaults = defaultSession();
  const symbol = (params.get('symbol') ?? defaults.symbol).trim().toUpperCase();
  const date = params.get('date') ?? defaults.date;
  const time = params.get('time') ?? defaults.time;
  const interval = intervals.find((i) => i === (params.get('interval') ?? defaults.interval));
  if (
    !/^[A-Z][A-Z0-9.-]{0,9}$/.test(symbol) ||
    !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
    !Number.isFinite(Date.parse(date)) ||
    new Date(date).toISOString().slice(0, 10) !== date ||
    date < minMarketDate ||
    date > new Date().toLocaleDateString('en-CA', { timeZone: zone }) ||
    !/^\d\d:[0-5]\d$/.test(time) ||
    time < '09:30' ||
    time > '15:59' ||
    !interval
  )
    return null;
  const from = params.get('from');
  const span = params.get('span');
  if (
    from !== null &&
    (!/^\d{4}-\d{2}-\d{2}$/.test(from) ||
      !Number.isFinite(Date.parse(from)) ||
      new Date(from).toISOString().slice(0, 10) !== from ||
      from < minMarketDate ||
      from > date ||
      !isCalendar(interval))
  )
    return null;
  if (span !== null && (span !== 'day' || interval === '2s' || isCalendar(interval))) return null;
  return {
    symbol,
    date,
    time: span ? '09:30' : time,
    interval,
    ...(from ? { from } : {}),
    ...(span === 'day' ? { span } : {}),
  };
}
export function sessionQuery(s: Session) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(s)) if (value !== undefined) query.set(key, value);
  return query.toString();
}
export function emptyChart(message: string): ChartData {
  return {
    bars: [],
    name: '',
    exchange: '',
    currency: '',
    status: 'UNAVAILABLE',
    sources: [],
    warnings: [],
    error: message,
  };
}
