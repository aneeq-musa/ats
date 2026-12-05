'use client';

import { useEffect, useEffectEvent, useMemo, useState, type CSSProperties } from 'react';
import { dateLabel, dayKey, isCalendar, price, timeLabel, volume, zone, type Bar, type Interval } from '@/lib/market';
import type { Layer, Marker } from '@/lib/research/studies';
import { fitView, initialVisibleBars, zoomView, type ChartView } from './viewport';
import { lowerBound, type ChartBoundary, type ChartPreview, type ChartTrade, type History } from './chart-data';
import ChartDataWindow from './chart-data-window';
import { useMarketChart } from './use-market-chart';
import { createPortal } from 'react-dom';
import styles from './market-chart.module.css';

const empty: never[] = [];

export default function MarketChart({
  bars, symbol, interval, timeZone = zone, expanded = false,
  layers = empty, markers = empty, trades = empty, previews = empty, boundaries,
  markedTime, markRevision, history, onDrill, onHover, onSelect, onVisibleChange, dataWindowSlot,
}: {
  bars: Bar[];
  symbol: string;
  interval: Interval;
  timeZone?: string;
  expanded?: boolean;
  layers?: Layer[];
  markers?: Marker[];
  trades?: ChartTrade[];
  previews?: ChartPreview[];
  boundaries?: ChartBoundary[];
  markedTime?: number;
  markRevision?: number;
  history?: History;
  onDrill?: (bar: Bar) => void;
  onHover?: (bar: Bar | undefined) => void;
  onSelect?: (bar: Bar) => void;
  onVisibleChange?: (view: ChartView) => void;
  /** Renders the data window into this element. `null` while the element is mounting. */
  dataWindowSlot?: HTMLElement | null;
}) {
  const [tradeId, setTradeId] = useState('');
  const [showLevels, setShowLevels] = useState(false);
  const [previewTime, setPreviewTime] = useState<number>();
  const selectedPreviews = useMemo(() => previews.filter((preview) => preview.t === previewTime), [previews, previewTime]);
  function select(bar: Bar) {
    setPreviewTime(bar.t);
    onSelect?.(bar);
  }
  const focused = trades.find((trade) => trade.id === tradeId);
  const { host, view, active, setActive, navigate, locate, selectBar, resumeHover } = useMarketChart({
    bars, interval, timeZone, layers, markers, trades, focused, showLevels, previews: selectedPreviews,
    boundaries, markedTime, history, onVisibleChange, onHover, onSelect: select, onDrill,
  });
  const locateMarked = useEffectEvent(() => {
    if (markedTime === undefined) return;
    const bar = bars[lowerBound(bars, markedTime, (item) => item.t)];
    if (bar?.t === markedTime) {
      locate(markedTime);
      selectBar(bar, true);
    }
  });
  const hasMarkedBar = markedTime !== undefined && bars[lowerBound(bars, markedTime, (bar) => bar.t)]?.t === markedTime;
  useEffect(() => {
    if (hasMarkedBar) locateMarked();
  }, [hasMarkedBar, markedTime, markRevision]);

  const markedIndex = active ?? markedTime;
  const index = lowerBound(bars, markedIndex ?? Infinity, (bar) => bar.t);
  const selectedIndex = bars[index]?.t === markedIndex && index < bars.length ? index : Math.min(bars.length - 1, view.start + Math.max(view.count - 1, 0));
  const selected = bars[selectedIndex];
  const from = bars[view.start];
  const to = bars[view.start + view.count - 1];
  const paneCount = layers.filter((layer) => !layer.overlay && layer.traces.some(
    (trace) => !trace.hidden && trace.values.some(Number.isFinite))).length;
  const formatTime = timeZone === zone ? (time: number) =>
    !isCalendar(interval) && from && to && dayKey(from.t) !== dayKey(to.t)
      ? dateLabel(dayKey(time)) + ' ' + timeLabel(time, interval)
      : timeLabel(time, interval) :
    (time: number) => new Date(time).toLocaleString('en-US', { timeZone });
  const move = (amount: number) => navigate(view.start + amount, view.count);
  const zoom = (factor: number) => {
    const next = zoomView(bars.length, view, factor, 0.5);
    navigate(next.start, next.count);
  };
  const dataWindow = selected && <ChartDataWindow docked={!!dataWindowSlot} bar={selected} index={selectedIndex} layers={layers}
    bars={bars} visible={[view.start, view.start + view.count]}
    interval={interval} timeZone={timeZone} oldestLoaded={bars[0].t} oldestStored={history?.oldestStored} coverageStart={history?.coverageStart} />;
  return (
    <div className={expanded ? `${styles.chart} ${styles.expanded}` : styles.chart}>
      {!bars.length && <p className="helper">No candles in this window.</p>}
      {trades.length > 0 && (
        <div className={styles.tradeControls}>
          <label>
            Focus trade{' '}
            <select value={focused?.id ?? ''} onChange={(event) => {
              const id = event.target.value;
              setTradeId(id);
              const trade = trades.find((item) => item.id === id);
              if (trade) locate(trade.entry.t, trade.exit.t);
            }}>
              <option value="">All trades</option>
              {trades.map((trade, i) => <option key={trade.id} value={trade.id}>
                #{i + 1} · {trade.side === 1 ? 'Long' : 'Short'} · {formatTime(trade.entry.t)}
              </option>)}
            </select>
          </label>
          <label><input type="checkbox" checked={showLevels} onChange={(event) => setShowLevels(event.target.checked)} /> All trade levels</label>
        </div>
      )}
      <div className={styles.frame}>
        {selected && (
          <div className={styles.legend}>
            <strong>{symbol} · {interval}</strong>
            <span className={selected.close >= selected.open ? styles.up : styles.down}>
              O {price(selected.open)} · H {price(selected.high)} · L {price(selected.low)} · C {price(selected.close)} · Vol {volume(selected.volume)}
            </span>
            {selected.partial && <span>Partial</span>}
          </div>
        )}
        <div
          ref={host}
          className={styles.canvas}
          style={{ '--study-panes': paneCount } as CSSProperties}
          tabIndex={0}
          role="group"
          aria-label={`${symbol} ${interval} price and volume chart. Use the left and right arrow keys to inspect candles.`}
          onBlur={() => setActive(undefined)}
          onPointerMoveCapture={(event) => {
            if (event.movementX || event.movementY) resumeHover();
          }}
          onKeyDown={(event) => {
            if (event.key === 'Escape') { setActive(undefined); return; }
            if (event.key === 'Enter' && selected && (onDrill || onSelect || previews.length)) {
              event.preventDefault();
              (onDrill ?? select)(selected);
            }
            if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
            event.preventDefault();
            const next = fitView(bars.length, 1, selectedIndex + (event.key === 'ArrowLeft' ? -1 : 1)).start;
            if (next < view.start) move(next - view.start);
            if (next >= view.start + view.count) move(next - view.start - view.count + 1);
            if (bars[next]) selectBar(bars[next]);
          }}
        />
        {history?.state === 'loading' && <span className={styles.history} role="status">Loading older bars…</span>}
        {history?.state === 'error' && <button className={styles.history} onClick={history.loadOlder}>Retry loading older bars</button>}
        {view.start + view.count < bars.length && (
          <button className={styles.latest} aria-label="Jump to latest candle" title="Jump to latest candle"
            onClick={() => {
              setActive(undefined);
              const count = Math.min(view.count, initialVisibleBars);
              navigate(bars.length - count, count);
            }}>→</button>
        )}
      </div>
      {from && to && (
        <div className="view-tools">
          <span>{formatTime(from.t)} – {formatTime(to.endT ?? to.t)} · {timeZone === zone ? 'Eastern time' : timeZone}</span>
          <div>
            <button aria-label="Pan earlier" disabled={view.start === 0 && history?.state !== 'idle'} onClick={() => {
              if (view.start === 0) history?.loadOlder();
              else move(-Math.max(1, Math.round(view.count / 3)));
            }}>←</button>
            <button aria-label="Zoom out" disabled={view.count >= bars.length} onClick={() => zoom(2)}>−</button>
            <button aria-label="Zoom in" disabled={view.count <= 1} onClick={() => zoom(0.5)}>+</button>
            <button disabled={view.count === bars.length} onClick={() => navigate(0, bars.length)}>Fit range</button>
            <button aria-label="Pan later" disabled={view.start + view.count >= bars.length} onClick={() => move(Math.max(1, Math.round(view.count / 3)))}>→</button>
          </div>
        </div>
      )}
      {dataWindowSlot === undefined ? dataWindow : dataWindowSlot && createPortal(dataWindow, dataWindowSlot)}
      {!!previews.length && (
        <p className="drill-hint">
          {selectedPreviews.length
            ? 'Projected entry and exit levels for the selected signal.'
            : 'Select a matching signal candle to preview its entry and exit levels.'}
        </p>
      )}
      {onDrill && <p className="drill-hint">Double-click a candle or press Enter on it to open {interval === '1d' ? 'its minute bars' : 'its daily bars'}.</p>}
    </div>
  );
}
