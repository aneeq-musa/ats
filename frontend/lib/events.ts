import 'server-only';
import { readDataExport, readFoundation } from './client';
import { minMarketDate } from './market';
import type { MarketEvents } from './research/studies';

type Row = Record<string, unknown>;
type Envelope = { data: Row[]; meta: { page?: { next?: string | null }; download?: { url: string } } };

async function readAll(operation: 'get_corporate_actions' | 'get_earnings', symbol: string, signal?: AbortSignal) {
  const rows: Row[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < 20; page++) {
    const result = await readFoundation<Envelope>(operation, {
      instrument: symbol, start: minMarketDate, end: new Date().toISOString().slice(0, 10), cursor,
    }, signal);
    const data = result.meta.download
      ? (await readDataExport<{ data: Row[] }>(result.meta.download.url, signal)).data
      : result.data;
    if (Array.isArray(data)) rows.push(...data);
    cursor = result.meta.page?.next ?? undefined;
    if (!cursor) return rows;
  }
  throw new Error('Too many pages of event data.');
}

/** Dates a VWAP can be anchored to. */
export async function loadMarketEvents(symbol: string, signal?: AbortSignal): Promise<MarketEvents> {
  const [actions, earnings] = await Promise.all([
    readAll('get_corporate_actions', symbol, signal),
    readAll('get_earnings', symbol, signal),
  ]);
  const exDates = (...types: string[]) => [...new Set(actions.flatMap((row) =>
    types.includes(String(row.action_type)) && typeof row.ex_date === 'string' ? [row.ex_date] : []))].sort();
  // Only rows with an observed release time can anchor; quarter-end estimate rows carry none.
  const reported = earnings.flatMap((row) => {
    const t = typeof row.actual_reported_at === 'string' ? Date.parse(row.actual_reported_at) : NaN;
    return Number.isFinite(t) ? [t] : [];
  });
  return {
    earnings: [...new Set(reported)].sort((a, b) => a - b),
    dividends: exDates('CASH_DIVIDEND'),
    splits: exDates('SPLIT', 'REVERSE_SPLIT'),
  };
}
