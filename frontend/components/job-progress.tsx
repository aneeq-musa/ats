'use client';
import { useEffect, useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
type Job = { id: number; state: string; error?: string | null };
const labels: Record<string, string> = {
  QUEUED: 'Waiting for a worker',
  RUNNING: 'Fetching prices',
  DONE: 'Finished',
  FAILED: 'Failed',
  UNKNOWN: 'Status unavailable',
};
export default function JobProgress({ ids }: { ids: number[] }) {
  const router = useRouter(),
    [pending, transition] = useTransition();
  const [jobs, setJobs] = useState<Job[]>([]),
    [error, setError] = useState(false),
    [retry, setRetry] = useState(0);
  const query = ids.join(',');
  useEffect(() => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function check() {
      try {
        const res = await fetch('/api/jobs?ids=' + query, {
          signal: abort.signal,
          cache: 'no-store',
        });
        if (!res.ok) throw Error();
        const body: { jobs: Job[] } = await res.json();
        if (abort.signal.aborted) return;
        setError(false);
        setJobs(body.jobs);
        if (body.jobs.every((j) => j.state === 'DONE')) {
          transition(() => router.refresh());
          return;
        }
        if (body.jobs.some((j) => ['QUEUED', 'RUNNING'].includes(j.state)))
          timer = setTimeout(check, 3500);
      } catch {
        if (!abort.signal.aborted) {
          setError(true);
          timer = setTimeout(check, 10000);
        }
      }
    }
    void check();
    return () => {
      abort.abort();
      clearTimeout(timer);
    };
  }, [query, retry, router]);
  const failed = jobs.some((j) => j.state === 'FAILED' || j.state === 'UNKNOWN');
  return (
    <section className="job-panel" aria-label="Historical data jobs">
      <strong>
        {failed
          ? 'Historical data needs attention'
          : pending
            ? 'Loading the completed window'
            : 'Retrieving historical data'}
      </strong>
      <p>
        {error
          ? 'Job status is temporarily unavailable. Checking again shortly.'
          : failed
            ? 'Review the job status below. Retry the window to request missing prices again.'
            : 'The chart refreshes automatically when the jobs for this window finish.'}
      </p>
      <ul>
        {ids.map((id) => {
          const j = jobs.find((x) => x.id === id);
          return (
            <li key={id}>
              Job #{id} · {j ? labels[j.state] || j.state : 'Checking status'}
              {j?.error && ' · ' + j.error}
            </li>
          );
        })}
      </ul>
      {(failed || error) && (
        <button
          className="button"
          onClick={() => {
            if (failed) transition(() => router.refresh());
            setRetry((n) => n + 1);
          }}
        >
          {failed ? 'Retry window' : 'Check now'}
        </button>
      )}
    </section>
  );
}
