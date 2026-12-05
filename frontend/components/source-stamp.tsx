import type { ChartData } from '@/lib/market';

/** Provider, feed and coverage of the prices on screen. */
export default function SourceStamp({ data }: { data: ChartData }) {
  const list = (key: 'provider' | 'feed') => [...new Set(data.sources.map((s) => s[key]))].join(', ');
  const provider = list('provider').replace(/^./, (c) => c.toUpperCase());
  const complete = data.status === 'COMPLETE';
  return (
    <p className="stamp">
      <span className={complete ? 'dot' : 'dot warn'} aria-hidden="true" />
      {[provider, list('feed'), data.status.toLowerCase().replaceAll('_', ' ') + ' coverage']
        .filter(Boolean)
        .join(' · ')}
    </p>
  );
}
