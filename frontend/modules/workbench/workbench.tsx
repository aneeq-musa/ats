'use client';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  sessionQuery,
  strategySession,
  ranges,
  rangeStart,
  historyStart,
  isCalendar,
  dayKey,
  timeLabel,
  type Range,
  type Bar,
} from '@/lib/market';
import { useState, useCallback } from 'react';
import {
  ArrowDownLeft,
  ArrowUpRight,
  ChartCandlestick,
  ChartNoAxesCombined,
  Expand,
  Minimize,
  RefreshCw,
  Waves,
} from 'lucide-react';
import { intervals, price, type Session, type ChartData } from '@/lib/market';
import { fitView, zoomView, type View } from './viewport';
import WindowSummary from './window-summary';
import BarExplorer from './bar-explorer';
import ContextPanel from './context-panel';
import PricePlot from './price-plot';
import StudyPicker, { StudyChips, useStudies } from './study-picker';
import type { Study } from '@/lib/research/studies';
type Props = {
  session: Session;
  catalog: Study[];
  data: ChartData;
  update: (s: Partial<Session>) => void;
  refresh: () => void;
  editWindow: (historical?: boolean) => void;
  builderEnabled: boolean;
};
export default function Workbench({
  session: s,
  catalog,
  data: d,
  update,
  refresh,
  editWindow,
  builderEnabled,
}: Props) {
  const markedTime = Number(useSearchParams().get('candle'));
  const [line, setLine] = useState(false),
    [large, setLarge] = useState(false);
  const total = d.bars.length;
  const { active, layers, toggle } = useStudies(catalog, d.bars, s.interval);
  const [window, setWindow] = useState<View | null>(null);
  const view = window ? fitView(total, window.count, window.start) : { start: 0, count: total };
  const bars = d.bars.slice(view.start, view.start + view.count);
  const first = bars[0],
    last = bars.at(-1);
  const zoom = useCallback(
    (factor: number, anchor = 0.5) =>
      setWindow((old) =>
        zoomView(
          total,
          old ? fitView(total, old.count, old.start) : { start: 0, count: total },
          factor,
          anchor,
        ),
      ),
    [total],
  );
  function move(amount: number) {
    setWindow(fitView(total, view.count, view.start + amount));
  }
  function selectRange(range: Range) {
    if (range === '1D') update({ from: undefined, span: 'day', time: '09:30', interval: '1m' });
    else
      update({
        from: rangeStart(s.date, range),
        span: undefined,
        interval: range === '10Y' ? '1M' : range === '5Y' ? '1w' : '1d',
      });
  }
  function drill(bar: Bar) {
    if (s.interval === '1w' || s.interval === '1M')
      update({
        interval: '1d',
        from: dayKey(bar.t),
        date: dayKey(bar.endT ?? bar.t),
        span: undefined,
      });
    else if (s.interval === '1d')
      update({ interval: '1m', from: undefined, date: dayKey(bar.t), span: 'day', time: '09:30' });
  }
  const change = last ? last.close - first.open : 0;
  const exchanges: Record<string, string> = { XNAS: 'Nasdaq', XNYS: 'NYSE', ARCX: 'NYSE Arca' };
  return (
    <>
      <div className={'workgrid' + (large ? ' expanded' : '')}>
        <section className="card chartcard">
          <div className="cardhead">
            <h2>
              <span className="iconbadge">
                <ChartCandlestick size={17} />
              </span>
              Price chart
            </h2>
            <div className="chartstyle" aria-label="Chart style">
              <button
                className={!line ? 'on' : ''}
                aria-pressed={!line}
                onClick={() => setLine(false)}
              >
                <ChartCandlestick size={14} />
                Candles
              </button>
              <button
                className={line ? 'on' : ''}
                aria-pressed={line}
                onClick={() => setLine(true)}
              >
                <ChartNoAxesCombined size={14} />
                Line
              </button>
            </div>
          </div>
          <div className="instrumenthead">
            <div>
              <div className="asset-title">
                <h3>{d.name || s.symbol}</h3>
                <span className="ticker">{s.symbol}</span>
              </div>
              <p>
                {[exchanges[d.exchange] || d.exchange, d.currency, 'Historical · Raw prices']
                  .filter(Boolean)
                  .join('  ·  ')}
              </p>
            </div>
            <div className="quote">
              <strong>{last ? price(last.close) : '—'}</strong>
              {last && (
                <small className={change >= 0 ? 'pos' : 'neg'}>
                  {change >= 0 ? <ArrowUpRight size={13} /> : <ArrowDownLeft size={13} />}
                  {change >= 0 ? '+' : ''}
                  {price(change)} ({((change / first.open) * 100).toFixed(2)}%) <i>in window</i>
                </small>
              )}
            </div>
          </div>
          <div className="charttools">
            <div className="intervals" aria-label="Candle interval">
              {intervals.map((tf) => (
                <button
                  key={tf === '1w' ? 'Weekly' : tf === '1M' ? 'Monthly' : tf}
                  aria-pressed={tf === s.interval}
                  className={tf === s.interval ? 'on' : ''}
                  title={
                    tf === '1M'
                      ? 'Monthly candles'
                      : tf === '1w'
                        ? 'Weekly candles'
                        : tf === '1d'
                          ? 'Daily candles'
                          : tf + ' candles'
                  }
                  onClick={() =>
                    update({
                      interval: tf,
                      from: isCalendar(tf) ? historyStart(s) : undefined,
                      span: !isCalendar(tf) && tf !== '2s' ? s.span : undefined,
                    })
                  }
                >
                  {tf === '1w' ? 'Weekly' : tf === '1M' ? 'Monthly' : tf}
                </button>
              ))}
            </div>
            <div className="chartactions">
              <StudyPicker catalog={catalog} active={active} toggle={toggle} />
              <button
                title="Refresh data"
                aria-label="Refresh data"
                className="iconicon"
                onClick={refresh}
              >
                <RefreshCw size={15} />
              </button>
              <button
                className="iconicon"
                title="Expand chart"
                aria-label={large ? 'Restore chart size' : 'Expand chart'}
                onClick={() => setLarge(!large)}
              >
                {large ? <Minimize size={15} /> : <Expand size={15} />}
              </button>
            </div>
          </div>
          <div className="history-tools">
            <span>History</span>
            <div className="intervals" aria-label="History range">
              {ranges.map((range) => {
                const active =
                  range === '1D'
                    ? s.span === 'day'
                    : isCalendar(s.interval) && historyStart(s) === rangeStart(s.date, range);
                return (
                  <button
                    key={range}
                    aria-pressed={active}
                    className={active ? 'on' : ''}
                    onClick={() => selectRange(range)}
                  >
                    {range}
                  </button>
                );
              })}
            </div>
            <button className="textlink" onClick={() => editWindow(true)}>
              Custom dates
            </button>
          </div>
          <StudyChips active={active} toggle={toggle} />
          {last ? (
            <>
              <PricePlot
                onZoom={zoom}
                onPan={move}
                onDrill={isCalendar(s.interval) ? drill : undefined}
                markedTime={markedTime}
                layers={layers}
                start={view.start}
                bars={bars}
                interval={s.interval}
                line={line}
                large={large}
              />
              <div className="view-tools">
                <span>
                  {timeLabel(first.t, s.interval)} – {timeLabel(last.endT ?? last.t, s.interval)}
                </span>
                <div>
                  <button
                    title="Pan earlier"
                    aria-label="Pan earlier"
                    disabled={!view.start}
                    onClick={() => move(-Math.max(1, Math.round(view.count / 3)))}
                  >
                    ←
                  </button>
                  <button
                    aria-label="Zoom out"
                    disabled={view.count >= total}
                    onClick={() => zoom(2)}
                  >
                    −
                  </button>
                  <button aria-label="Zoom in" disabled={view.count <= 1} onClick={() => zoom(0.5)}>
                    +
                  </button>
                  <button disabled={view.count === total} onClick={() => setWindow(null)}>
                    Fit range
                  </button>
                  <button
                    title="Pan later"
                    aria-label="Pan later"
                    disabled={view.start + view.count >= total}
                    onClick={() => move(Math.max(1, Math.round(view.count / 3)))}
                  >
                    →
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className="empty">
              <Waves size={30} />
              <h3>
                {d.error
                  ? 'Market data unavailable'
                  : d.jobs?.length
                    ? 'Waiting for price history'
                    : d.unresolved
                      ? 'Instrument could not be resolved'
                      : 'No bars in this window'}
              </h3>
              <p>
                {d.error ||
                  (d.jobs?.length
                    ? 'The job tracker above shows the progress for this window.'
                    : d.unresolved
                      ? 'Check the ticker in Find instrument.'
                      : 'There are no recorded prices for this selection. Try a different trading date or start time.')}
              </p>
              <button className="button" onClick={d.error ? refresh : () => editWindow()}>
                {d.error ? 'Retry request' : 'Change window'}
              </button>
            </div>
          )}
        </section>
        <WindowSummary data={{ ...d, bars }} interval={s.interval} />
      </div>
      {d.warnings.length > 0 && (
        <div className="notice" role="status">
          {d.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </div>
      )}
      {builderEnabled && (
        <div className="next-action">
          <div>
            <strong>Test an idea on {s.symbol}</strong>
            <p>Check entry and exit rules against an intraday research window.</p>
          </div>
          <Link
            prefetch={false}
            className="button"
            href={
              '/strategy?' +
              sessionQuery(strategySession(s, last ? dayKey(last.endT ?? last.t) : s.date))
            }
          >
            Build a strategy →
          </Link>
        </div>
      )}
      <BarExplorer key={first?.t + '-' + last?.t} session={s} bars={bars} />
      <ContextPanel symbol={s.symbol} />
    </>
  );
}
