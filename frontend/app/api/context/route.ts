import { readFoundation } from '@/lib/client';
import type { Article, Context, ContextSection, Fact } from '@/lib/context';
import type { Source } from '@/lib/market';
type Section = {
  data: unknown;
  meta: {
    coverage: { status: string };
    warnings: { code: string; message: string }[];
    provenance: Source[];
    inline?: { truncated: boolean };
  };
};
function project<T>(
  s: Section,
  select: (r: Record<string, unknown>) => T | null,
): ContextSection<T> {
  const data: unknown[] = Array.isArray(s.data) ? s.data : [];
  const rows = data.flatMap((r) => {
    if (!r || typeof r !== 'object') return [];
    const value = select(r as Record<string, unknown>);
    return value ? [value] : [];
  });
  return {
    rows,
    status: s.meta.coverage.status,
    warnings: s.meta.warnings.map((w) => w.code + ' · ' + w.message),
    sources: s.meta.provenance.map(
      ({ provider, feed, quality_grade, fetched_at, served_from, is_fallback }) => ({
        provider,
        feed,
        quality_grade,
        fetched_at,
        served_from,
        is_fallback,
      }),
    ),
    truncated: !!s.meta.inline?.truncated,
  };
}
function article(r: Record<string, unknown>): Article | null {
  if (typeof r.headline !== 'string') return null;
  const url = typeof r.url === 'string' && /^https?:\/\//i.test(r.url) ? r.url : null;
  return {
    headline: r.headline,
    url,
    date: String(r.published_at ?? ''),
    publisher: String(r.publisher ?? 'Unknown publisher'),
    provider: String(r.provider ?? 'Unknown provider'),
  };
}
export async function GET(req: Request) {
  const symbol = new URL(req.url).searchParams.get('symbol') ?? '';
  if (!/^[A-Z][A-Z0-9.-]{0,9}$/.test(symbol))
    return Response.json({ error: 'Invalid symbol' }, { status: 400 });
  try {
    const { data } = await readFoundation<{ data: Record<string, Section> }>('get_snapshot', {
      instrument: symbol,
      bars_days: 1,
    });
    const context: Context = {
      news: project(data.news, article),
      related: project(data.news_context, article),
      facts: project<Fact>(data.fundamentals, (r) =>
        typeof r.value === 'number'
          ? {
              concept: String(r.concept),
              value: r.value,
              unit: String(r.unit),
              period: String(r.period_end),
            }
          : null,
      ),
    };
    return Response.json(context, { headers: { 'Cache-Control': 'no-store' } });
  } catch {
    return Response.json({ error: 'Instrument context is unavailable.' }, { status: 503 });
  }
}
