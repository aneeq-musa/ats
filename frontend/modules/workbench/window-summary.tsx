import { BarChart3, Check, ChevronDown, Database, ShieldCheck } from 'lucide-react';
import { dateLabel, dayKey, isCalendar, price, volume, trend, timeLabel, type Interval, type ChartData } from '@/lib/market';
const human = (s: string) => s.toLowerCase().replaceAll('_', ' ');
export default function WindowSummary({
  data: d,
  interval,
}: {
  data: ChartData;
  interval: Interval;
}) {
  const { bars } = d,
    first = bars[0],
    last = bars[bars.length - 1];
  const high = Math.max(...bars.map((b) => b.high)),
    low = Math.min(...bars.map((b) => b.low));
  const total = bars.reduce((n, b) => n + b.volume, 0);
  const sourceNames = [...new Set(d.sources.map((p) => p.provider))].join(', ');
  const format = (time: number) => isCalendar(interval)
    ? timeLabel(time, interval)
    : dateLabel(dayKey(time)) + ' · ' + timeLabel(time, interval);
  const stat = (n: number) => (last ? price(n) : '—');
  return (
    <aside className="rightcol">
      <section className="card stats">
        <div className="cardhead">
          <h2>
            <span className="iconbadge">
              <BarChart3 size={16} />
            </span>
            Window summary
          </h2>
        </div>
        <div className="statsbody">
          {last && (
            <p className="visible-period">
              {format(first.t)} – {format(last.endT ?? last.t)}
            </p>
          )}
          <div className="metrics">
            <div>
              <small>Open</small>
              <b>{stat(first?.open)}</b>
            </div>
            <div>
              <small>Last close</small>
              <b>{stat(last?.close)}</b>
            </div>
            <div>
              <small>High</small>
              <b>{stat(high)}</b>
            </div>
            <div>
              <small>Low</small>
              <b>{stat(low)}</b>
            </div>
          </div>
          <div className="range">
            <div>
              <small>Price range</small>
              {last && (
                <span>
                  {price(high - low)} {d.currency}
                </span>
              )}
            </div>
            <div className="rangebar">
              {last && (
                <i
                  style={{
                    left: (high === low ? 50 : ((last.close - low) / (high - low)) * 100) + '%',
                  }}
                />
              )}
            </div>
          </div>
          <dl className="facts">
            <div>
              <dt>Volume</dt>
              <dd>{last ? volume(total) : '—'}</dd>
            </div>
            <div>
              <dt>Visible bars</dt>
              <dd>{bars.length}</dd>
            </div>
            <div>
              <dt>Up / down / flat</dt>
              <dd>
                {['Up', 'Down', 'Flat']
                  .map((t) => bars.filter((b) => trend(b) === t).length)
                  .join(' / ')}
              </dd>
            </div>
          </dl>
        </div>
      </section>
      <section className="card source">
        <div className="cardhead">
          <h2>
            <span className="iconbadge">
              <Database size={16} />
            </span>
            Data source
          </h2>
        </div>
        <dl className="facts">
          <div>
            <dt>Provider</dt>
            <dd className="capitalize">{sourceNames || '—'}</dd>
          </div>
          <div>
            <dt>Feed</dt>
            <dd>{[...new Set(d.sources.map((p) => p.feed))].join(', ') || '—'}</dd>
          </div>
          <div>
            <dt>Loaded range coverage</dt>
            <dd>
              <span className={'pill ' + (d.status === 'COMPLETE' ? 'good' : 'warn')}>
                {d.status === 'COMPLETE' ? <Check size={12} /> : <ShieldCheck size={12} />}{' '}
                {human(d.status)}
              </span>
            </dd>
          </div>
        </dl>
        <details>
          <summary>
            Source details <ChevronDown size={13} />
          </summary>
          <ul>
            {d.sources.map((p, i) => (
              <li key={i}>
                {p.provider} · {p.feed} · {human(p.quality_grade)} · {human(p.served_from)}
                {p.is_fallback ? ' · fallback' : ''}
                <br />
                Fetched{' '}
                {p.fetched_at
                  ? new Date(p.fetched_at).toLocaleString('en-US', {
                      timeZone: 'America/New_York',
                    }) + ' ET'
                  : 'time unknown'}
              </li>
            ))}
          </ul>
          {!d.sources.length && <p>No source metadata returned.</p>}
        </details>
      </section>
    </aside>
  );
}
