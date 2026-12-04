import { olderWindow, tickWindowAt } from '@/lib/chart-history';
import { loadChart, loadHistoryMetadata } from '@/lib/foundation';
import { parseSession } from '@/lib/market';

export async function GET(request: Request) {
  const query = new URL(request.url).searchParams;
  const session = parseSession(query);
  const before = query.get('before');
  let window = session && before ? olderWindow(session, before) : null;
  if (!session || !window) return Response.json({ error: 'Invalid history boundary.' }, { status: 400 });

  let chart;
  if (window.previousSession) {
    // A real minute candle locates the previous session, including early closes.
    // Its prices stay out of the tick chart; the next request reads actual SIP trades.
    const lookup = await loadChart({ ...session, interval: '1m' }, false, window, request.signal);
    const last = lookup.bars.at(-1);
    if (last) {
      window = tickWindowAt(last);
      chart = await loadChart(session, false, window, request.signal);
    } else {
      chart = { ...lookup, sources: [] };
    }
  } else {
    chart = await loadChart(session, false, window, request.signal);
  }
  const unavailable = chart.warnings.some((warning) => warning.startsWith('HISTORY_NOT_AVAILABLE'));
  const incomplete = chart.status !== 'COMPLETE' && !unavailable;
  const error = chart.error ?? (chart.unresolved || (!chart.bars.length && incomplete)
    ? chart.warnings[0] ?? 'Earlier candles are temporarily unavailable.'
    : undefined);
  const metadata = !error && chart.bars.length
    ? await loadHistoryMetadata(session.symbol, session.interval, request.signal)
    : {};
  return Response.json({ ...chart, error, metadata, next: unavailable && !chart.bars.length ? undefined : window.next }, {
    status: error ? 503 : 200,
    headers: { 'Cache-Control': 'no-store' },
  });
}
