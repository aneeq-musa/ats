'use client';
import { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import type { Context, ContextSection } from '@/lib/context';
import { dateLabel } from '@/lib/market';
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 2 });
function SourceNote({ section }: { section: ContextSection<unknown> }) {
  return (
    <details className="context-source">
      <summary>Coverage · {section.status.toLowerCase()}</summary>
      {section.sources.map((s, i) => (
        <p key={i}>
          {s.provider} · {s.feed} · {s.quality_grade} · {s.served_from} · {s.fetched_at}
          {s.is_fallback ? ' · fallback' : ''}
        </p>
      ))}
      {section.truncated && <p>Showing a bounded selection.</p>}
      {section.warnings.map((w) => (
        <p key={w}>{w}</p>
      ))}
    </details>
  );
}
export default function ContextPanel({ symbol }: { symbol: string }) {
  const [tab, setTab] = useState<keyof Context>('news');
  const [data, setData] = useState<Context | null>(null),
    [error, setError] = useState(false),
    [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (data) return;
    const abort = new AbortController();
    fetch('/api/context?symbol=' + encodeURIComponent(symbol), { signal: abort.signal })
      .then((res) => {
        if (!res.ok) throw new Error();
        return res.json() as Promise<Context>;
      })
      .then(setData)
      .catch(() => {
        if (!abort.signal.aborted) setError(true);
      });
    return () => abort.abort();
  }, [symbol, attempt, data]);
  return (
    <section className="card contextcard">
      <div className="cardhead">
        <h2>Company context</h2>
        <span className="tabledate">Latest, not tied to the chart window</span>
      </div>
      <div className="context-tabs" role="group" aria-label="Company context">
        {(['news', 'related', 'facts'] as const).map((key, i) => (
          <button
            key={key}
            className={tab === key ? 'on' : ''}
            aria-pressed={tab === key}
            onClick={() => setTab(key)}
          >
            {['News', 'Related', 'Fundamentals'][i]}
          </button>
        ))}
      </div>
      <div className="contextbody" tabIndex={0} role="region" aria-label={`Company context for ${symbol}`}>
        {error ? (
          <button
            className="button"
            onClick={() => {
              setError(false);
              setAttempt((n) => n + 1);
            }}
          >
            Retry loading context
          </button>
        ) : !data ? (
          <p className="helper" role="status">Loading company data…</p>
        ) : (
          <>
            {!data[tab].rows.length && <p className="helper">No matching records returned.</p>}
            {tab === 'facts' ? (
              <dl className="facts context-facts">
                {data.facts.rows.map((f) => (
                  <div key={f.concept + f.unit}>
                    <dt>
                      {f.concept.replaceAll('_', ' ')}
                      <small>{f.period}</small>
                    </dt>
                    <dd title={f.value.toLocaleString('en-US') + ' ' + f.unit}>
                      {compact.format(f.value)} {f.unit}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              data[tab].rows.map((a, i) => (
                <article className="article" key={i}>
                  {a.url ? (
                    <a href={a.url} target="_blank" rel="noreferrer">
                      {a.headline} <ExternalLink />
                    </a>
                  ) : (
                    <strong>{a.headline}</strong>
                  )}
                  <small>
                    {a.date ? dateLabel(a.date.slice(0, 10)) + ' · ' : ''}
                    {a.publisher} via {a.provider}
                  </small>
                </article>
              ))
            )}
            <SourceNote section={data[tab]} />
          </>
        )}
      </div>
    </section>
  );
}
