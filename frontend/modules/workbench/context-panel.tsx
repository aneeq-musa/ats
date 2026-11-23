'use client';
import { useEffect, useState } from 'react';
import { BookOpen, ChevronDown, ExternalLink } from 'lucide-react';
import type { Context, ContextSection } from '@/lib/context';
import { dateLabel } from '@/lib/market';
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
  const [open, setOpen] = useState(false),
    [tab, setTab] = useState<keyof Context>('news');
  const [data, setData] = useState<Context | null>(null),
    [error, setError] = useState(false),
    [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!open || data) return;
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
  }, [symbol, open, attempt, data]);
  return (
    <section className="card contextcard">
      <button
        className="cardhead context-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span>
          <BookOpen size={16} />
          Instrument context
        </span>
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="phasebody">
          <p className="helper">
            Latest available company data for {symbol}, independent of the historical chart window.
          </p>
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
            <p role="status">Loading company data…</p>
          ) : (
            <>
              <div className="intervals">
                {(['news', 'related', 'facts'] as const).map((key, i) => (
                  <button
                    key={key}
                    className={tab === key ? 'on' : ''}
                    aria-pressed={tab === key}
                    onClick={() => setTab(key)}
                  >
                    {['Company news', 'Related stories', 'Fundamentals'][i]}
                  </button>
                ))}
              </div>
              {!data[tab].rows.length && <p className="helper">No matching records returned.</p>}
              {tab === 'facts' ? (
                <dl className="facts context-facts">
                  {data.facts.rows.map((f) => (
                    <div key={f.concept + f.unit}>
                      <dt>
                        {f.concept.replaceAll('_', ' ')} · {f.period}
                      </dt>
                      <dd>
                        {f.value.toLocaleString('en-US')} {f.unit}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                data[tab].rows.map((a, i) => (
                  <article className="article" key={i}>
                    <small>
                      {a.date ? dateLabel(a.date.slice(0, 10)) + ' · ' : ''}
                      {a.publisher} via {a.provider}
                    </small>
                    {a.url ? (
                      <a href={a.url} target="_blank" rel="noreferrer">
                        {a.headline} <ExternalLink size={12} />
                      </a>
                    ) : (
                      <strong>{a.headline}</strong>
                    )}
                  </article>
                ))
              )}
              <SourceNote section={data[tab]} />
            </>
          )}
        </div>
      )}
    </section>
  );
}
