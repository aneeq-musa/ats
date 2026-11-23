import 'server-only';
import { readFoundation, readDataExport } from './client';
import { aggregate, calendarBars } from './aggregate';
import {
  emptyChart,
  historyStart,
  isCalendar,
  seconds,
  zone,
  type Bar,
  type ChartData,
  type Session,
  type Source,
} from './market';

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
export async function loadChart(s: Session, queueMissing = false): Promise<ChartData> {
  const ticking = s.interval === '2s';
  const daily = isCalendar(s.interval);
  const startMinute = Number(s.time.slice(0, 2)) * 60 + Number(s.time.slice(3));
  const endMinute = s.span === 'day' ? 960 : Math.min(960, startMinute + (ticking ? 1 : 60));
  const endTime = [Math.floor(endMinute / 60), endMinute % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
  const day = Date.parse(s.date);
  const window = daily
    ? {
        start: historyStart(s),
        end: new Date(day + 86400000).toISOString().slice(0, 10),
      }
    : { start: s.date + 'T' + s.time, end: s.date + 'T' + endTime };
  const args = {
    instrument: s.symbol,
    ...window,
    timezone: zone,
    ...(ticking
      ? { kind: 'trades', limit: 5000 }
      : {
          timeframe: daily ? '1d' : '1m',
          export_format: 'json',
          feed: 'SIP',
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
      });
      for (const source of result.meta.provenance) sources.set(JSON.stringify(source), source);
      for (const w of result.meta.warnings) warnings.add(w.code + ' · ' + w.message);
      if (result.meta.download) {
        const full = await readDataExport<{ data: Row[] }>(result.meta.download.url);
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
    if (!daily && bars.length) {
      const open = new Date(bars[0].t).toLocaleTimeString('en-GB', {
        timeZone: zone,
        hourCycle: 'h23',
      });
      const [h, m, sec] = open.split(':').map(Number);
      const origin = Math.floor(bars[0].t / 1000) * 1000 - ((h * 60 + m - 570) * 60 + sec) * 1000;
      bars = aggregate(
        bars,
        seconds[s.interval] * 1000,
        origin,
        ticking ? undefined : seconds[s.interval] / 60,
      );
    }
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
