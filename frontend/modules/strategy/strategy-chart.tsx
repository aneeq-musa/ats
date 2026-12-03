'use client';
import { useMemo } from 'react';
import { ChartCandlestick, Waves } from 'lucide-react';
import {
  price,
  type ChartData,
  type Session,
} from '@/lib/market';
import type { Layer, Marker, Study } from '@/lib/research/studies';
import MarketChart from '@/components/charts/market-chart';
import type { ChartPreview, ChartTrade } from '@/components/charts/chart-data';
import ChartTimeControls from '@/components/charts/chart-time-controls';
import { useChartHistory } from '@/components/charts/use-chart-history';
import type { HistoryMetadata } from '@/lib/chart-history';
import StudyPicker, { StudyChips, useStudies } from '@/components/charts/study-picker';

export default function StrategyChart({
  data: initial,
  historyMetadata,
  session,
  catalog,
  pineLayer,
  markers,
  trades,
  previews,
  markedTime,
  markRevision,
  editWindow,
  update,
}: {
  data: ChartData;
  session: Session;
  catalog: Study[];
  historyMetadata: HistoryMetadata;
  pineLayer?: Layer;
  markers?: Marker[];
  trades?: ChartTrade[];
  previews?: ChartPreview[];
  markedTime?: number;
  markRevision?: number;
  editWindow: () => void;
  update: (session: Partial<Session>) => void;
}) {
  const { history, data } = useChartHistory(initial, session, historyMetadata);
  const { active, layers, toggle, setStudies } = useStudies(catalog, data.bars, session.interval);
  const chartLayers = useMemo(() => {
    if (!pineLayer?.traces.length) return layers;
    const earlier = new Array<number>(data.bars.length - initial.bars.length).fill(NaN);
    return [...layers, {
      ...pineLayer,
      traces: pineLayer.traces.map((trace) => ({ ...trace, values: [...earlier, ...trace.values] })),
    }];
  }, [layers, pineLayer, data.bars.length, initial.bars.length]);
  const total = initial.bars.length;
  const last = data.bars.at(-1);
  const pine = pineLayer;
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
          <ChartTimeControls session={session} update={update} />
          <StudyPicker catalog={catalog} active={active} toggle={toggle} setStudies={setStudies} />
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
        <MarketChart
          symbol={session.symbol}
          bars={data.bars}
          interval={session.interval}
          layers={chartLayers}
          history={history}
          markers={markers}
          trades={trades}
          previews={previews}
          markedTime={markedTime}
          markRevision={markRevision}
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
          {total.toLocaleString()} candles · {initial.status.toLowerCase()} coverage
        </span>
        {(!!markers?.length || !!trades?.length) && (
          <span className="pine-marker-key">
            <i className="pos">▲</i> Buy <i className="neg">▼</i> Short <i>●</i> Exit
            {trades?.some((trade) => trade.outcome) && <> <i className="pos">●</i> Target <i className="neg">■</i> Stop</>}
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
