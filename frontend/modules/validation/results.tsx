import { useState } from 'react';
import { dateLabel, price, timeLabel } from '@/lib/market';
import { describeRules, type Version } from '@/lib/research/rules';
import { summarize, type DayResult } from '@/lib/research/comparison';
const pct = (n: number | null) => (n === null ? '—' : n.toFixed(3) + '%');
export default function Results({
  days,
  minimum,
  cost,
  version,
}: {
  days: DayResult[];
  minimum: number;
  cost: number;
  version: Version;
}) {
  const r = summarize(days, minimum),
    [page, setPage] = useState(0);
  const interval = version.session.interval;
  const blocked = [
    {
      label: 'Price conditions failed',
      count: r.counts.price,
      detail: 'The candle did not match the saved price pattern.',
    },
    {
      label: 'Volume filter failed',
      count: r.counts.volume,
      detail: 'Price matched, but volume did not exceed the previous candle.',
    },
    {
      label: 'Entry confirmation failed',
      count: r.counts.confirmation,
      detail: 'Price and volume passed, but the next candle did not close higher than it opened.',
    },
  ];
  function download() {
    const url = URL.createObjectURL(
      new Blob(
        [
          JSON.stringify(
            {
              schemaVersion: 1,
              strategy: version,
              parameters: { costBps: cost, minimumTrades: minimum },
              summary: r,
              days,
            },
            null,
            2,
          ),
        ],
        { type: 'application/json' },
      ),
    );
    const a = document.createElement('a');
    a.href = url;
    a.download = version.session.symbol + '-validation-' + days[0].date + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="card report">
      <div className="cardhead">
        <h2>Validation results</h2>
      </div>
      <div className="phasebody">
        <h3>
          {r.verdict === 'Too few trades'
            ? r.trades.length + ' of ' + minimum + ' required trades observed'
            : r.verdict}
        </h3>
        <p>
          {r.incomplete
            ? 'Only ' +
              r.completeDays +
              ' of ' +
              days.length +
              ' windows had complete coverage and enough consecutive candles to test. Review the dates below before interpreting the averages.'
            : r.missing
              ? 'The rules produced ' +
                r.trades.length +
                ' completed ' +
                (r.trades.length === 1 ? 'trade' : 'trades') +
                '. You need ' +
                r.missing +
                ' more to reach your minimum of ' +
                minimum +
                '. Try a longer test length above to collect more observations.'
              : r.verdict === 'Met the comparison criteria'
                ? 'The sample met your trade minimum. Its average return after costs was positive and exceeded the baseline.'
                : 'The trade count met your minimum. ' +
                  ((r.net ?? 0) <= 0
                    ? 'The average trade after costs was zero or negative. '
                    : '') +
                  ((r.difference ?? 0) <= 0 ? 'The strategy did not outperform the baseline.' : '')}
        </p>
        <h3 className="form-section">Where the signals went</h3>
        <p className="helper">
          {r.candles} candles across {days.length} requested windows. {r.counts.history} lacked
          enough consecutive complete bars for the lookback, entry and holding period. Of the{' '}
          {r.eligible} eligible candles, {r.trades.length} led to simulated trades.
        </p>
        <dl className="diagnostics">
          {blocked
            .filter((item) => item.count > 0)
            .map((item) => (
              <div key={item.label}>
                <dt>
                  {item.label}
                  <small>{item.detail}</small>
                </dt>
                <dd>{item.count}</dd>
              </div>
            ))}
        </dl>
        <details className="samples">
          <summary>Inspect signal decisions</summary>
          <p>{describeRules(version.rules)}</p>
          {days.map((day) => {
            const rejected = day.examples.find((e) => e.state === 'Failed'),
              passed = day.examples.find((e) => e.state === 'Passed');
            return (
              <div key={day.date}>
                <b>{dateLabel(day.date)}</b>
                {[passed, rejected].map(
                  (e) =>
                    e && (
                      <p key={e.t}>
                        {timeLabel(e.t, interval)} ET · {e.state} · {e.reason}
                      </p>
                    ),
                )}
                {!passed && !rejected && <p>{day.examples[0]?.reason ?? 'No candles returned.'}</p>}
              </div>
            );
          })}
        </details>
        <h3 className="form-section">Trade performance</h3>
        <div className="report-metrics">
          <div>
            <small>Strategy average</small>
            <strong>{pct(r.net)}</strong>
          </div>
          <div>
            <small>Baseline average</small>
            <strong>{pct(r.baseline)}</strong>
          </div>
          <div>
            <small>Difference</small>
            <strong>{r.difference === null ? '—' : r.difference.toFixed(3) + ' pp'}</strong>
          </div>
          <div>
            <small>Winning trades</small>
            <strong>
              {r.wins} / {r.trades.length}
            </strong>
          </div>
        </div>
        <p className="helper">
          Returns are per trade after {cost} basis points of costs. The baseline buys each of the{' '}
          {r.eligible} eligible candles with the same exits. The difference is measured in
          percentage points. Each signal is simulated independently, so holding periods may overlap.
        </p>
        {r.trades.length > 0 && (
          <details className="samples">
            <summary>Wins, losses and exits</summary>
            <p>
              Average winning trade {pct(r.averageWin)} · Average losing trade {pct(r.averageLoss)}
            </p>
            <p>
              {r.exits.stop} stop exits · {r.exits.target} target exits · {r.exits.time}{' '}
              holding-period exits.
            </p>
          </details>
        )}
        <details
          className="samples"
          open={
            days.some(
              (d) =>
                d.coverage !== 'COMPLETE' ||
                d.error ||
                !d.examples.some((e) => e.baseline !== undefined),
            ) || undefined
          }
        >
          <summary>Coverage by date</summary>
          {days.map((d) => (
            <div key={d.date}>
              <b>{dateLabel(d.date)}</b> · {d.coverage.toLowerCase()} ·{' '}
              {d.examples.filter((e) => e.baseline !== undefined).length} eligible candles ·{' '}
              {d.examples.filter((e) => e.trade).length} trades
              {d.error && <p>{d.error}</p>}
              {d.warnings.map((w) => (
                <p key={w}>{w}</p>
              ))}
            </div>
          ))}
        </details>
        <h3 className="form-section">Simulated trades</h3>
        {r.trades.length ? (
          <>
            <div className="tablescroll">
              <table>
                <thead>
                  <tr>
                    {[
                      'Signal (ET)',
                      'Entry (ET)',
                      'Exit (ET)',
                      'Buy price',
                      'Sell price',
                      'Exit reason',
                      'Net return',
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {r.trades.slice(page * 10, page * 10 + 10).map((t) => (
                    <tr key={t.t}>
                      <td>
                        {t.date} · {timeLabel(t.t, interval)}
                      </td>
                      <td>{timeLabel(t.barTime, interval)}</td>
                      <td>{timeLabel(t.exitTime ?? t.barTime, interval)}</td>
                      <td>{price(t.entry)}</td>
                      <td>{price(t.exit)}</td>
                      <td>{t.exitReason}</td>
                      <td>{pct(t.net)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {r.trades.length > 10 && (
              <div className="tablefoot">
                <button className="button" disabled={!page} onClick={() => setPage(page - 1)}>
                  Previous
                </button>
                Page {page + 1} of {Math.ceil(r.trades.length / 10)}
                <button
                  className="button"
                  disabled={(page + 1) * 10 >= r.trades.length}
                  onClick={() => setPage(page + 1)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        ) : (
          <p className="helper">
            No completed trades in the selected windows. Review coverage and the saved entry rule.
          </p>
        )}
        <button className="button" onClick={download}>
          Download validation JSON
        </button>
      </div>
    </section>
  );
}
