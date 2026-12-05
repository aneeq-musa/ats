'use client';
import { useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { price, sessionQuery, timeLabel, type Session } from '@/lib/market';
import type { Example } from '@/lib/research/rules';
const states = ['Passed', 'Failed', 'Insufficient data'] as const;
export default function Preview({ examples, session }: { examples: Example[]; session: Session }) {
  const [filter, setFilter] = useState<Example['state']>('Passed');
  const matches = examples.filter((e) => e.state === filter);
  return (
    <>
      <div className="result-tabs" aria-label="Example outcome">
        {states.map((state) => (
          <button
            key={state}
            className={state === filter ? 'selected' : ''}
            aria-pressed={state === filter}
            onClick={() => setFilter(state)}
          >
            {state} <b>{examples.filter((e) => e.state === state).length}</b>
          </button>
        ))}
      </div>
      <div className="example-evidence">
        {matches.length === 0 ? (
          <p className="helper">
            No examples in this group. Select another outcome to inspect the candles.
          </p>
        ) : (
          matches.map((e) => (
            <article key={e.t}>
              <div className="example-heading">
                <time>{timeLabel(e.t, session.interval)} ET</time>
                <a
                  target="_blank"
                  rel="noopener"
                  href={'/?' + sessionQuery(session) + '&candle=' + e.t}
                >
                  Locate on chart <ArrowUpRight />
                </a>
              </div>
              <p>{e.reason}</p>
              {e.trade && (
                <small>
                  Entry at {timeLabel(e.trade.barTime, session.interval)} ET · Buy at{' '}
                  {price(e.trade.entry)} · Exit at {price(e.trade.exit)} at{' '}
                  {timeLabel(e.trade.exitTime ?? e.trade.barTime, session.interval)} ET (
                  {e.trade.exitReason.toLowerCase()})
                </small>
              )}
            </article>
          ))
        )}
      </div>
    </>
  );
}
