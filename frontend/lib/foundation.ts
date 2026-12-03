import 'server-only';
import { readFoundation, readDataExport } from './client';
import { aggregateSessions, calendarBars } from './aggregate';
import {
  emptyChart,
  historyStart,
  isCalendar,
  zone,
  type Bar,
  type ChartData,
  type Interval,
  type Session,
  type Source,
} from './market';

import { periodStart, type HistoryMetadata } from './chart-history';

type ChartWindow = { start: string; end: string };
const chartFeed = 'SIP';
type DataStatus = {
  bar_bounds?: Record<string, Record<string, { oldest_bar_at?: string }>>;
  datasets?: Record<string, unknown>;
};

export async function loadHistoryMetadata(symbol: string, interval: Interval, signal?: AbortSignal): Promise<HistoryMetadata> {
  if (interval === '2s') return {};
  const dataset = isCalendar(interval) ? 'bars_1d' : 'bars_1m';
  try {
    const status = await readFoundation<{ data: DataStatus; meta: { download?: { url: string } } }>(
      'data_status', { instrument: symbol, dataset: 'bars' }, signal,
    );
    const oldest = Date.parse(status.data.bar_bounds?.[dataset]?.[chartFeed]?.oldest_bar_at ?? '');
    if (Number.isFinite(oldest)) return { oldestStored: oldest };
    // Older API deployments expose coverage windows in the full status export.
    const full = status.meta.download ? await readDataExport<{ data: DataStatus }>(status.meta.download.url, signal) : status;
    const ranges = full.data.datasets?.[dataset];
    let earliest = Infinity;
    if (Array.isArray(ranges)) {
      for (const range of ranges) {
        if (range?.feed !== chartFeed || range?.status !== 'COMPLETE' || typeof range.from !== 'string') continue;
        const start = Date.parse(range.from);
        if (Number.isFinite(start)) earliest = Math.min(earliest, start);
      }
    }
    return Number.isFinite(earliest) ? { coverageStart: earliest } : {};
  } catch {
    return {};
  }
}

type Row = {
  ts: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  is_partial?: boolean;
  has_gaps?: boolean;
  price: number;
  size: number;
  raw_timestamp?: string;
};
type Envelope = {
  data: Row[] | object;
  meta: {
    coverage: { status: string; job_ids?: number[] };
    provenance: Source[];
    warnings: { code: string; message: string }[];
    instrument?: { name: string; primary_exchange: string; currency?: string };
    page: { next?: string; next_page_token?: string | null };
    download?: { url: string; rows: number };
    inline?: { truncated?: boolean };
  };
};
export async function loadChart(
  s: Session,
  queueMissing = false,
  page?: ChartWindow,
  signal?: AbortSignal,
): Promise<ChartData> {
  const ticking = s.interval === '2s';
  const daily = isCalendar(s.interval);
  const startMinute = Number(s.time.slice(0, 2)) * 60 + Number(s.time.slice(3));
  const endMinute = s.span === 'day' ? 960 : Math.min(960, startMinute + (ticking ? 1 : 60));
  const endTime = [Math.floor(endMinute / 60), endMinute % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
  const day = Date.parse(s.date);
  const { start, end } = page ?? (daily
    ? {
        start: s.from ?? periodStart(historyStart(s), s.interval),
        end: new Date(day + 86400000).toISOString().slice(0, 10),
      }
    : { start: s.date + 'T' + s.time, end: s.date + 'T' + endTime });
  const args = {
    instrument: s.symbol,
    start,
    end,
    timezone: zone,
    ...(ticking
      ? { kind: 'trades', limit: 5000 }
      : {
          timeframe: daily ? '1d' : '1m',
          export_format: 'json',
          feed: chartFeed,
          adjustment: 'RAW',
          max_wait_ms: queueMissing ? 0 : 30000,
        }),
  };
  try {
    const rows: Row[] = [];
    const sources = new Map<string, Source>();
    const warnings = new Set<string>();
    let token: string | undefined;
    let cursor: string | undefined;
    let result: Envelope;
    let pages = 0;
    do {
      result = await readFoundation<Envelope>(ticking ? 'get_ticks' : 'get_bars', {
        ...args,
        page_token: token,
        cursor,
      }, signal);
      for (const source of result.meta.provenance) sources.set(JSON.stringify(source), source);
      for (const w of result.meta.warnings) warnings.add(w.code + ' · ' + w.message);
      if (result.meta.download) {
        const full = await readDataExport<{ data: Row[] }>(result.meta.download.url, signal);
        if (!Array.isArray(full.data) || full.data.length !== result.meta.download.rows) {
          throw new Error('Incomplete price data export.');
        }
        rows.push(...full.data);
      } else if (Array.isArray(result.data)) rows.push(...result.data);

      if (ticking) {
        if (!('next_page_token' in result.meta.page) && result.meta.download) {
          throw new Error(
            'Data foundation needs the tick export pagination update. Rebuild the app service.',
          );
        }
        token =
          ('next_page_token' in result.meta.page
            ? result.meta.page.next_page_token
            : result.meta.page.next) || undefined;
      } else cursor = result.meta.download ? undefined : result.meta.page.next || undefined;
      pages++;
    } while ((token || cursor) && pages < 12);
    let bars: Bar[] = rows
      .map((r) =>
        ticking
          ? {
              t: Date.parse(r.ts),
              open: r.price,
              high: r.price,
              low: r.price,
              close: r.price,
              volume: r.size,
              partial: false,
            }
          : {
              t: Date.parse(r.ts),
              open: r.open,
              high: r.high,
              low: r.low,
              close: r.close,
              volume: r.volume,
              partial: Boolean(r.is_partial || r.has_gaps),
            },
      )
      .filter((b) => Object.values(b).every((v) => typeof v === 'boolean' || Number.isFinite(v)))
      .sort((a, b) => a.t - b.t);
    if (!daily) bars = aggregateSessions(bars, s.interval);
    if (s.interval === '1w' || s.interval === '1M') bars = calendarBars(bars, s.interval);
    const capped = Boolean(token || cursor);
    if (capped) {
      warnings.add('The page limit was reached. The final candle may be incomplete.');
      if (bars.length) bars[bars.length - 1].partial = true;
    }
    if (bars.some((b) => b.partial))
      warnings.add('The chart includes partial candles. Strategy evaluation skips them.');
    const info = result.meta.instrument;
    return {
      bars,
      jobs: result.meta.coverage.job_ids ?? [],
      unresolved:
        !info && !Array.isArray(result.data) && result.meta.coverage.status === 'UNAVAILABLE',
      name: info?.name || s.symbol,
      exchange: info?.primary_exchange || '',
      currency: info?.currency || '',
      status: capped ? 'PARTIAL' : result.meta.coverage.status,
      sources: [...sources.values()],
      warnings: [...warnings],
    };
  } catch (error) {
    const message = error instanceof Error ? error.message : '';
    return emptyChart(
      message.startsWith('Data foundation') || message.startsWith('The local frontend')
        ? message
        : 'The data foundation could not complete this request. Check the local service and refresh.',
    );
  }
}
