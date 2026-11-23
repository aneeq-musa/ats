'use client';
import { useState, useSyncExternalStore } from 'react';
import { dateLabel } from '@/lib/market';
import type { Version } from '@/lib/research/rules';
import { summarize, type DayResult } from '@/lib/research/comparison';

type Review = {
  id: string;
  decision: string;
  note: string;
  first: string;
  last: string;
  verdict: string;
  trades: number;
  net: number | null;
  baseline: number | null;
  cost: number;
  minimum: number;
  created: string;
};
function subscribe(cb: () => void) {
  window.addEventListener('storage', cb);
  window.addEventListener('ats-review', cb);
  return () => {
    window.removeEventListener('storage', cb);
    window.removeEventListener('ats-review', cb);
  };
}
function read(id: string) {
  try {
    const prefix = 'ats.review.' + id + '.';
    return JSON.stringify(
      Object.keys(localStorage)
        .filter((k) => k.startsWith(prefix))
        .sort()
        .map((k) => localStorage.getItem(k)),
    );
  } catch {
    return '[]';
  }
}
function records(raw: string): Review[] {
  return (JSON.parse(raw) as string[])
    .flatMap((value) => {
      try {
        const r = JSON.parse(value);
        return r &&
          ['decision', 'note', 'first', 'last', 'verdict', 'created', 'id'].every(
            (k) => typeof r[k] === 'string',
          ) &&
          [r.trades, r.cost, r.minimum].every(Number.isFinite) &&
          [r.net, r.baseline].every((x) => x === null || Number.isFinite(x))
          ? [r as Review]
          : [];
      } catch {
        return [];
      }
    })
    .sort((a, b) => b.created.localeCompare(a.created));
}
type Props = { version: Version; days: DayResult[] | null; minimum: number; cost: number };
export default function Review({ version, days, minimum, cost }: Props) {
  const [decision, setDecision] = useState('Keep researching'),
    [note, setNote] = useState(''),
    [feedback, setFeedback] = useState('');
  const raw = useSyncExternalStore(
    subscribe,
    () => read(version.id),
    () => '[]',
  );
  const saved = records(raw);
  function save() {
    if (!days?.length) return;
    const r = summarize(days, minimum);
    const review: Review = {
      id: crypto.randomUUID(),
      decision,
      note: note.trim(),
      first: days[0].date,
      last: days[days.length - 1].date,
      verdict: r.verdict,
      trades: r.trades.length,
      net: r.net,
      baseline: r.baseline,
      cost,
      minimum,
      created: new Date().toISOString(),
    };
    try {
      localStorage.setItem('ats.review.' + version.id + '.' + review.id, JSON.stringify(review));
      window.dispatchEvent(new Event('ats-review'));
      setNote('');
      setFeedback('Review saved to this version in this browser.');
    } catch {
      setFeedback('Browser storage is unavailable. Your review could not be saved.');
    }
  }
  if (!days && !saved.length) return null;
  return (
    <section className="card library">
      <div className="cardhead">
        <h2>Research decisions</h2>
      </div>
      <div className="phasebody">
        {days && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
          >
            <div className="formpair">
              <label>
                Decision
                <select value={decision} onChange={(e) => setDecision(e.target.value)}>
                  {['Keep researching', 'Shortlist for further testing', 'Park this idea'].map(
                    (x) => (
                      <option key={x}>{x}</option>
                    ),
                  )}
                </select>
              </label>
              <label>
                Research note (optional)
                <input
                  maxLength={500}
                  value={note}
                  placeholder="What would you test next?"
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
            </div>
            <button className="button">Save review</button> <span role="status">{feedback}</span>
          </form>
        )}
        {saved.map((r) => (
          <article key={r.id} className="review-row">
            <strong>{r.decision}</strong>
            <small>
              {dateLabel(r.first)} – {dateLabel(r.last)} · {r.verdict} · {r.trades} trades ·{' '}
              {r.cost} bp cost · {r.minimum} trades required
            </small>
            <p>
              Average after costs {r.net === null ? '—' : r.net.toFixed(3) + '%'} · Baseline{' '}
              {r.baseline === null ? '—' : r.baseline.toFixed(3) + '%'}
            </p>
            {r.note && <p>{r.note}</p>}
          </article>
        ))}
      </div>
    </section>
  );
}
