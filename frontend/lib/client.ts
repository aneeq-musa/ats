import 'server-only';

export async function readFoundation<T>(
  operation: 'get_bars' | 'get_ticks' | 'data_status' | 'get_snapshot' | 'job_status'
    | 'get_corporate_actions' | 'get_earnings',
  args: object,
  signal?: AbortSignal,
): Promise<T> {
  return request<T>('/v1/' + operation, args, signal);
}

export function readIndicatorCatalog<T>(): Promise<T> {
  return request<T>('/v1/indicators');
}

export async function readDataExport<T>(path: string, signal?: AbortSignal): Promise<T> {
  if (!/^\/v1\/download\/[A-Za-z0-9_-]+\.[a-f0-9]{64}$/.test(path)) {
    throw new Error('Invalid data export handle.');
  }
  return request<T>(path, undefined, signal);
}

async function request<T>(path: string, args?: object, signal?: AbortSignal): Promise<T> {
  const key = process.env.ATS_API_KEY;
  if (!key) throw new Error('The local frontend needs its ATS consumer key.');
  const url = process.env.ATS_API_URL || 'http://127.0.0.1:8000';
  const res = await fetch(url + path, {
    method: args ? 'POST' : 'GET',
    redirect: 'error',
    cache: 'no-store',
    headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' },
    body: JSON.stringify(args),
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(40000)]) : AbortSignal.timeout(40000),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const code =
      typeof body.error === 'string' && /^[A-Z_0-9]+$/.test(body.error)
        ? body.error
        : String(res.status);
    throw new Error('Data foundation returned ' + code + '. Try refreshing this window.');
  }
  return res.json();
}
