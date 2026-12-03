import { useMemo } from 'react';
import { ChartNoAxesCombined } from 'lucide-react';
import { price, timeLabel, type Bar, type Session } from '@/lib/market';
import { markToMarket, type Backtest } from '@/lib/research/pine-backtest';
import EquityChart from '@/components/charts/equity-chart';

const money = new Intl.NumberFormat('en-US', {
  maximumFractionDigits: 2,
  minimumFractionDigits: 2,
  signDisplay: 'exceptZero',
});

export default function PineReport({
  report,
  session,
  title,
  bars,
  currency,
  onLocate,
}: {
  report?: Backtest;
  session: Session;
  title?: string;
  bars: Bar[];
  currency: string;
  onLocate: (time: number) => void;
}) {
  const performance = useMemo(() => report ? markToMarket(bars, report) : [], [bars, report]);
  const trades = report?.trades ?? [];
  const wins = trades.filter((trade) => trade.pnl > 0).length;
  const losses = trades.filter((trade) => trade.pnl < 0).length;
  const pnl = trades.reduce((sum, trade) => sum + trade.pnl, 0);
  return (
    <section className="card pine-report" aria-labelledby="pine-report">
      <div className="cardhead">
        <h2 id="pine-report">
          <ChartNoAxesCombined size={17} /> Backtest report
        </h2>
        {title && (
          <span className="helper">
            {title} · {bars.length.toLocaleString()} candles
          </span>
        )}
      </div>
      {report && bars.length ? (
        <>
          <dl className="pine-metrics">
            <div>
              <dt>Closed trades</dt>
              <dd>{trades.length}</dd>
            </div>
            <div>
              <dt>Win rate</dt>
              <dd>{trades.length ? ((100 * wins) / trades.length).toFixed(1) + '%' : '–'}</dd>
            </div>
            <div>
              <dt>Wins / losses</dt>
              <dd>
                {wins} <small>/</small> {losses}
              </dd>
            </div>
            <div>
              <dt>Realized P&amp;L {currency && `(${currency})`}</dt>
              <dd className={pnl > 0 ? 'pos' : pnl < 0 ? 'neg' : ''}>{money.format(pnl)}</dd>
            </div>
          </dl>
          <p className="pine-model">
            One unit per position, zero trading costs. Realized P&amp;L includes closed trades only.
            {report.open && ' One position remains open at the end of the window.'}
            {report.pending > 0 && ' Orders on the final bar await a fill.'}
            {report.skipped > 0 &&
              ` ${report.skipped} pending order(s) skipped across incomplete candles or gaps.`}
          </p>
          {performance.length > 0 && (
            <EquityChart points={performance} baseline={0} unit={currency ? currency + ' per unit' : 'P&L per unit'}
              benchmarkLabel="Buy & hold, one unit" />
          )}
          {trades.length > 0 ? (
            <div className="pine-trade-scroll" tabIndex={0} aria-label="Closed trades">
              <table className="pine-trades">
                <thead>
                  <tr>
                    <th scope="col">Side</th>
                    <th scope="col">Entry</th>
                    <th scope="col">Exit</th>
                    <th scope="col">P&amp;L per unit</th>
                  </tr>
                </thead>
                <tbody>
                  {[...trades].reverse().map((trade, index) => (
                    <tr key={`${trade.exit.t}-${index}`}>
                      <td>{trade.side === 1 ? 'Long' : 'Short'}</td>
                      <td>
                        <button className="textlink" onClick={() => onLocate(trade.entry.t)}>
                          {timeLabel(trade.entry.t, session.interval)}
                        </button>{' '}
                        <span>{price(trade.entry.price)}</span>
                      </td>
                      <td>
                        <button className="textlink" onClick={() => onLocate(trade.exit.t)}>
                          {timeLabel(trade.exit.t, session.interval)}
                        </button>{' '}
                        <span>{price(trade.exit.price)}</span>
                      </td>
                      <td className={trade.pnl > 0 ? 'pos' : trade.pnl < 0 ? 'neg' : ''}>
                        {money.format(trade.pnl)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="pine-report-empty">No trades closed in this window.</p>
          )}
        </>
      ) : (
        <p className="pine-report-empty">
          {!bars.length
            ? 'Choose a window with historical candles to backtest.'
            : title
              ? 'This indicator adds chart plots. Run a Pine strategy to simulate trades.'
              : 'Run a Pine strategy to see trade fills and performance for this window.'}
        </p>
      )}
    </section>
  );
}
