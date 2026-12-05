'use client';
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { dateLabel, sessionQuery, zone, type ChartData, type Session } from '@/lib/market';
import { useLibrary } from '@/lib/research/library';
import { evaluate, describeRules, walkthrough, type Version } from '@/lib/research/rules';
import { nextWeekday, testDates, type DayResult } from '@/lib/research/comparison';
import Review from './review';
import Results from './results';

export default function Validation({
  session,
  builderEnabled,
  preferredId,
}: {
  session: Session;
  builderEnabled: boolean;
  preferredId: string;
}) {
  const versions = useLibrary(),
    [id, setId] = useState(preferredId);
  const selected = id ? versions.find((v) => v.id === id) : versions[0];
  return (
    <>
      <section className="card">
        <div className="cardhead">
          <h2>Choose a saved strategy</h2>
        </div>
        <div className="phasebody">
          {versions.length > 0 && (
            <>
              <label htmlFor="version">Version to test</label>
              <select
                id="version"
                value={selected?.id || ''}
                onChange={(e) => setId(e.target.value)}
              >
                {!selected && <option value="">Select a version in this browser</option>}
                {versions.map((v) => (
                  <option value={v.id} key={v.id}>
                    {v.name} · {v.session.symbol} · {v.session.date} · saved{' '}
                    {new Date(v.saved).toLocaleString()}
                  </option>
                ))}
              </select>
            </>
          )}
          {!selected && (
            <>
              <h3>
                {id ? 'This version is unavailable in this browser' : 'Start with one trading idea'}
              </h3>
              <p className="helper">
                First inspect an idea on a historical window and save its rules. Then return here to
                test those exact rules on later prices, including trading costs.
              </p>
              {builderEnabled && (
                <div className="save-actions">
                  <Link prefetch={false} className="primary" href={walkthrough}>
                    Start with the SPY example
                  </Link>
                  <Link
                    prefetch={false}
                    className="button"
                    href={'/strategy?' + sessionQuery(session)}
                  >
                    Build my own strategy
                  </Link>
                </div>
              )}
            </>
          )}
          {selected && (
            <p className="helper">
              {describeRules(selected.rules)} · {selected.session.interval} candles from{' '}
              {selected.session.time} ET · Researched {dateLabel(selected.session.date)}
            </p>
          )}
        </div>
      </section>
      {selected && <Run key={selected.id} version={selected} builderEnabled={builderEnabled} />}
    </>
  );
}
function Run({ version: v, builderEnabled }: { version: Version; builderEnabled: boolean }) {
  const earliest = nextWeekday(v.session.date),
    today = new Date().toLocaleDateString('en-CA', { timeZone: zone });
  const [start, setStart] = useState(earliest),
    [count, setCount] = useState(
      () => [5, 3, 1].find((n) => (testDates(earliest, n).at(-1) ?? '') <= today) ?? 1,
    ),
    [cost, setCost] = useState(5),
    [minimum, setMinimum] = useState(3);
  const [days, setDays] = useState<DayResult[] | null>(null),
    [progress, setProgress] = useState(''),
    [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const dates = testDates(start, count),
    last = dates.at(-1);
  function reset() {
    controller.current?.abort();
    setProgress('');
    setDays(null);
    setError('');
  }
  const unavailable = earliest > today;
  const invalid =
    !last ||
    start < earliest ||
    last > today ||
    [0, 6].includes(new Date(start + 'T12:00Z').getUTCDay());
  async function run() {
    reset();
    if (invalid || !Number.isFinite(cost) || !Number.isInteger(minimum)) return;
    const abort = new AbortController();
    controller.current = abort;
    const results: DayResult[] = [];
    try {
      for (const date of dates) {
        setProgress(
          'Checking ' +
            (results.length + 1) +
            ' of ' +
            dates.length +
            ' · ' +
            dateLabel(date) +
            '…',
        );
        const res = await fetch('/api/chart?' + sessionQuery({ ...v.session, date }), {
          signal: abort.signal,
          cache: 'no-store',
        });
        const data: ChartData = await res.json();
        if (abort.signal.aborted) return;
        results.push({
          date,
          coverage: data.status || 'UNAVAILABLE',
          warnings: data.warnings || [],
          error: data.error || (!res.ok ? 'Could not load this window.' : undefined),
          examples: res.ok ? evaluate(data.bars, v.session.interval, v.rules, cost) : [],
        });
      }
      setDays(results);
    } catch {
      if (!abort.signal.aborted)
        setError('The request was interrupted. Run the test again to load these windows.');
    } finally {
      if (!abort.signal.aborted) setProgress('');
    }
  }
  return (
    <>
      <section className="card library">
        <div className="cardhead">
          <h2>Test on later dates</h2>
        </div>
        <div className="phasebody">
          {unavailable ? (
            <>
              <p className="notice">
                This version was researched on {dateLabel(v.session.date)}. Its first later weekday
                is {dateLabel(earliest)}. Select an older saved version to run a test today.
              </p>
              {builderEnabled && (
                <Link className="textlink" href={walkthrough}>
                  Use the historical SPY example <ArrowRight />
                </Link>
              )}
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void run();
              }}
            >
              <div className="test-inputs">
                <label>
                  First test date
                  <input
                    type="date"
                    required
                    value={start}
                    min={earliest}
                    max={today}
                    onChange={(e) => {
                      reset();
                      setStart(e.target.value);
                    }}
                  />
                </label>
                <label>
                  Test length
                  <select
                    value={count}
                    onChange={(e) => {
                      reset();
                      setCount(Number(e.target.value));
                    }}
                  >
                    {[1, 3, 5, 10, 20].map((n) => (
                      <option key={n} value={n}>
                        {n} {n === 1 ? 'weekday' : 'weekdays'}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Cost per trade (basis points)
                  <input
                    type="number"
                    required
                    min="0"
                    max="1000"
                    step="0.1"
                    value={Number.isFinite(cost) ? cost : ''}
                    onChange={(e) => {
                      reset();
                      setCost(e.target.valueAsNumber);
                    }}
                  />
                </label>
                <label>
                  Minimum trades
                  <input
                    required
                    type="number"
                    min="1"
                    max="10000"
                    step="1"
                    value={Number.isFinite(minimum) ? minimum : ''}
                    onChange={(e) => {
                      reset();
                      setMinimum(e.target.valueAsNumber);
                    }}
                  />
                </label>
              </div>
              <p className="helper">
                {last && 'Test ends ' + dateLabel(last) + '. '}Each date uses the saved intraday
                window. Weekends are skipped. The cost includes entry and exit together (5 basis
                points = 0.05%).
              </p>
              {invalid && (
                <p className="notice">
                  Choose a weekday after the research date and a test length that ends by today.
                </p>
              )}
              <button className="primary" disabled={!!progress || invalid}>
                Run comparison
              </button>{' '}
              {progress && (
                <button type="button" className="button" onClick={reset}>
                  Cancel
                </button>
              )}
              <span className="run-status" role="status">
                {progress}
              </span>
            </form>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      </section>
      {days && <Results days={days} cost={cost} minimum={minimum} version={v} />}
      <Review
        key={days ? dates.join() + cost + minimum : 'history'}
        version={v}
        days={days}
        minimum={minimum}
        cost={cost}
      />
    </>
  );
}
