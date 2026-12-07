import { ChevronDown } from 'lucide-react';
import type { ChartData } from '@/lib/market';
import SourceStamp from '@/components/source-stamp';

const human = (s: string) => s.toLowerCase().replaceAll('_', ' ');

/** Provenance of the loaded prices. Reference material, so it sits last and closed. */
export default function DataSource({ data: d }: { data: ChartData }) {
  return (
    <details className="card source">
      <summary>
        <h2>Data source</h2>
        <SourceStamp data={d} />
        <span>
          Details <ChevronDown />
        </span>
      </summary>
      <ul>
        {d.sources.map((p, i) => (
          <li key={i}>
            {p.provider} · {p.feed} · {human(p.quality_grade)} · {human(p.served_from)}
            {p.is_fallback ? ' · fallback' : ''} · fetched{' '}
            {p.fetched_at
              ? new Date(p.fetched_at).toLocaleString('en-US', { timeZone: 'America/New_York' }) + ' ET'
              : 'time unknown'}
          </li>
        ))}
        {!d.sources.length && <li>No source metadata returned.</li>}
      </ul>
    </details>
  );
}
