import { loadChart } from '@/lib/foundation';
import { parseSession } from '@/lib/market';
export async function GET(req: Request) {
  const session = parseSession(new URL(req.url).searchParams);
  if (!session)
    return Response.json({ error: 'Invalid instrument, interval, or session.' }, { status: 400 });
  const chart = await loadChart(session);
  return Response.json(chart, {
    status: chart.error ? 503 : 200,
    headers: { 'Cache-Control': 'no-store' },
  });
}
