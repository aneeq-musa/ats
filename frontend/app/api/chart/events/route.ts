import { loadMarketEvents } from '@/lib/events';

export async function GET(request: Request) {
  const symbol = new URL(request.url).searchParams.get('symbol') ?? '';
  if (!/^[A-Z][A-Z0-9.-]{0,9}$/.test(symbol))
    return Response.json({ error: 'Invalid symbol' }, { status: 400 });
  try {
    return Response.json(await loadMarketEvents(symbol, request.signal), {
      headers: { 'Cache-Control': 'no-store' },
    });
  } catch {
    return Response.json({ error: 'Event dates are unavailable.' }, { status: 503 });
  }
}
