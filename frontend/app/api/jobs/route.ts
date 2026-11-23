import { readFoundation } from '@/lib/client';
export async function GET(req: Request) {
  const value = new URL(req.url).searchParams.get('ids') || '';
  if (!/^\d{1,10}(,\d{1,10}){0,7}$/.test(value))
    return Response.json({ error: 'Invalid job IDs' }, { status: 400 });
  const ids = Array.from(new Set(value.split(',').map(Number)));
  if (ids.some((id) => id < 1)) return Response.json({ error: 'Invalid job IDs' }, { status: 400 });
  try {
    const jobs = await Promise.all(
      ids.map(async (id) => {
        const { data } = await readFoundation<{ data: { state: string; error?: string } | null }>(
          'job_status',
          { job_id: id },
        );
        return { id, state: data?.state || 'UNKNOWN', error: data?.error || null };
      }),
    );
    return Response.json({ jobs }, { headers: { 'Cache-Control': 'no-store' } });
  } catch {
    return Response.json({ error: 'Job status is temporarily unavailable.' }, { status: 503 });
  }
}
