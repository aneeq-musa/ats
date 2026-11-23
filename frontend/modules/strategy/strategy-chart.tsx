'use client';
import { useCallback, useState } from 'react';
import { ChartCandlestick, Maximize2, Minus, Plus, Waves } from 'lucide-react';
import {
  historyStart,
  intervals,
  isCalendar,
  price,
  type ChartData,
  type Session,
} from '@/lib/market';
import type { Layer, Marker, Study } from '@/lib/research/studies';
import PricePlot from '../workbench/price-plot';
import StudyPicker, { StudyChips } from '../workbench/study-picker';
import { fitView, zoomView, type View } from '../workbench/viewport';

export default function StrategyChart({
  data,
  session,
  catalog,
  active,
  toggle,
  layers,
  markers,
  markedTime,
  editWindow,
  update,
}: {
  data: ChartData;
  session: Session;
  catalog: Study[];
  active: Study[];
  toggle: (id: string) => void;
  layers: Layer[];
  markers: Marker[];
  markedTime?: number;
  editWindow: () => void;
  update: (session: Partial<Session>) => void;
}) {
  const total = data.bars.length;
  const [window, setWindow] = useState<View | null>(null);
  const view = window
    ? fitView(total, window.count, window.start)
    : { start: 0, count: total };
  const { start } = view;
  const visible = data.bars.slice(start, start + view.count);
  const zoom = useCallback(
    (factor: number, anchor = 0.5) => {
      setWindow(zoomView(total, { count: view.count, start }, factor, anchor));
    },
    [total, start, view.count],
  );
  const last = data.bars.at(-1);
  const pine = layers.find((layer) => layer.id === 'pine');
  return (
    <section className="card strategy-chart" aria-labelledby="strategy-price-chart">
      <div className="strategy-chart-head">
        <div className="strategy-instrument">
          <span className="iconbadge">
            <ChartCandlestick size={18} />
          </span>
          <div>
            <h2 id="strategy-price-chart">{session.symbol}</h2>
            <small>
              {data.name !== session.symbol ? data.name : data.exchange || 'Historical prices'}
            </small>
          </div>
        </div>
        {last && (
          <div className="strategy-quote">
            <strong>{price(last.close)}</strong>
            <small>{data.currency || 'Last close'}</small>
          </div>
        )}
      </div>
      <div className="strategy-chart-toolbar">
        <div className="strategy-chart-controls">
          <select
            aria-label="Candle interval"
            value={session.interval}
            onChange={(e) => {
              const interval = intervals.find((value) => value === e.target.value);
              if (interval)
                update({
                  interval,
                  from: isCalendar(interval) ? historyStart(session) : undefined,
                  span: isCalendar(interval) || interval === '2s' ? undefined : session.span,
                });
            }}
          >
            {intervals.map((value) => (
              <option key={value} value={value}>
                {value === '1w' ? 'Weekly' : value === '1M' ? 'Monthly' : value}
              </option>
            ))}
          </select>
          <StudyPicker catalog={catalog} active={active} toggle={toggle} />
        </div>
        <div className="strategy-chart-controls strategy-zoom">
          <button
            className="iconicon"
            aria-label="Zoom out"
            disabled={view.count >= total}
            onClick={() => zoom(2)}
          >
            <Minus size={15} />
          </button>
          <button
            className="iconicon"
            aria-label="Zoom in"
            disabled={view.count <= 1}
            onClick={() => zoom(0.5)}
          >
            <Plus size={15} />
          </button>
          <button
            className="iconicon"
            aria-label="Fit range"
            title="Fit range"
            disabled={!window}
            onClick={() => setWindow(null)}
          >
            <Maximize2 size={14} />
          </button>
        </div>
      </div>
      <StudyChips active={active} toggle={toggle} />
      {pine?.traces.length ? (
        <div className="pine-chart-legend" aria-label="Pine plots">
          {pine.traces.map((trace, i) => (
            <span key={i}>
              <i style={{ backgroundColor: trace.color }} />
              {trace.label}
            </span>
          ))}
        </div>
      ) : null}
      {last ? (
        <PricePlot
          bars={visible}
          interval={session.interval}
          layers={layers}
          start={start}
          markers={markers}
          markedTime={markedTime}
          line={false}
          large={false}
          research
          onZoom={zoom}
          onPan={(by) => setWindow(fitView(total, view.count, start + by))}
        />
      ) : (
        <div className="empty strategy-empty">
          <Waves size={28} />
          <h3>{data.error ? 'Market data unavailable' : 'No historical candles'}</h3>
          <p>
            {data.error ||
              (data.jobs?.length
                ? 'The data request is in progress.'
                : 'Select another symbol or research window.')}
          </p>
          <button className="button" onClick={editWindow}>
            Change window
          </button>
        </div>
      )}
      <div className="strategy-chart-foot">
        <span>
          {total.toLocaleString()} candles · {data.status.toLowerCase()} coverage
        </span>
        {markers.length > 0 && (
          <span className="pine-marker-key">
            <i className="pos">▲</i> Buy <i className="neg">▼</i> Short <i>●</i> Exit
          </span>
        )}
      </div>
      {data.warnings.length > 0 && (
        <details className="strategy-chart-warnings">
          <summary>Data notes ({data.warnings.length})</summary>
          <ul>
            {data.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
