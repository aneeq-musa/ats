'use client';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  sessionQuery,
  strategySession,
  isCalendar,
  dayKey,
  type Bar,
} from '@/lib/market';
import { useState } from 'react';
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
import { price, type Session, type ChartData } from '@/lib/market';
import { initialVisibleBars, visibleView, type ChartView } from '@/components/charts/viewport';
import WindowSummary from './window-summary';
import BarExplorer from './bar-explorer';
import ContextPanel from './context-panel';
import MarketChart from '@/components/charts/market-chart';
import ChartTimeControls from '@/components/charts/chart-time-controls';
import { useChartHistory } from '@/components/charts/use-chart-history';
import type { HistoryMetadata } from '@/lib/chart-history';
import StudyPicker, { StudyChips, useStudies } from '@/components/charts/study-picker';
import type { Study } from '@/lib/research/studies';
type Props = {
  session: Session;
  catalog: Study[];
  data: ChartData;
  historyMetadata: HistoryMetadata;
  update: (s: Partial<Session>) => void;
  refresh: () => void;
  editWindow: () => void;
  builderEnabled: boolean;
};
export default function Workbench({
  session: s,
  catalog,
  data: initial,
  historyMetadata,
  update,
  refresh,
  editWindow,
  builderEnabled,
}: Props) {
  const candle = useSearchParams().get('candle');
  const markedTime = candle === null ? undefined : Number(candle);
  const [line, setLine] = useState(false),
    [large, setLarge] = useState(false);
  const { data: d, history } = useChartHistory(initial, s, historyMetadata);
  const { active, layers, errors, toggle, setStudies, settings } = useStudies(catalog, d.bars, s.interval, s.symbol);
  const [viewState, setView] = useState<ChartView | null>(null);
  const view = viewState && visibleView(d.bars, viewState);
  const bars = view ? d.bars.slice(view.start, view.start + view.count) : d.bars.slice(-initialVisibleBars);
  const first = bars[0], last = bars.at(-1);
  function visibleWindow(next: ChartView) {
    setView((previous) => previous?.start === next.start && previous.count === next.count && previous.anchor === next.anchor ? previous : next);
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
            <ChartTimeControls session={s} update={update} />
            <div className="chartactions">
              <StudyPicker catalog={catalog} active={active} toggle={toggle} setStudies={setStudies} />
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
          <StudyChips active={active} errors={errors} settings={settings} toggle={toggle} />
          {d.bars.length ? (
            <MarketChart
              symbol={s.symbol}
              bars={d.bars}
              interval={s.interval}
              line={line}
              expanded={large}
              layers={layers}
              markedTime={markedTime}
              history={history}
              onVisibleChange={visibleWindow}
              onDrill={isCalendar(s.interval) ? drill : undefined}
            />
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
