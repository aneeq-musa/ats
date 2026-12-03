'use client';
import { useMemo, useState } from 'react';
import { Blocks, Code2 } from 'lucide-react';
import {
  sessionQuery,
  type Bar,
  type ChartData,
  type Interval,
  type Session,
} from '@/lib/market';
import { pineExample, runPine } from '@/lib/research/pine';
import { savePine } from '@/lib/research/pine-library';
import type { Marker, Study } from '@/lib/research/studies';
import type { ChartPreview, ChartTrade } from '@/components/charts/chart-data';
import type { HistoryMetadata } from '@/lib/chart-history';
import StrategyChart from './strategy-chart';
import RulesBuilder from './rules-builder';
import PineEditor from './pine-editor';
import PineReport from './pine-report';

type AppliedScript = {
  source: string;
  bars: Bar[];
  interval: Interval;
  result: ReturnType<typeof runPine>;
};

export default function Builder({
  data,
  historyMetadata,
  session,
  idea,
  validationEnabled,
  catalog,
  update,
  editWindow,
}: {
  data: ChartData;
  historyMetadata: HistoryMetadata;
  session: Session;
  idea: string;
  validationEnabled: boolean;
  catalog: Study[];
  update: (session: Partial<Session>) => void;
  editWindow: () => void;
}) {
  const [mode, setMode] = useState<'pine' | 'rules'>(idea ? 'rules' : 'pine');
  const [source, setSource] = useState('');
  const [applied, setApplied] = useState<AppliedScript>();
  const [selected, setSelected] = useState('');
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [located, setLocated] = useState<{ window: string; time: number; click: number }>();
  const window = sessionQuery(session);
  const appliedState = useMemo(() => {
    if (!applied) return {};
    if (applied.bars === data.bars && applied.interval === session.interval)
      return { result: applied.result };
    try {
      return { result: runPine(applied.source, data.bars, session.interval) };
    } catch (error) {
      return {
        error:
          error instanceof Error ? error.message : 'The script could not run in this window.',
      };
    }
  }, [applied, data.bars, session.interval]);
  const result = appliedState.result;
  const report = result?.report;
  const pineTrades = useMemo(() => report?.trades.map((trade, index) => ({
    ...trade, id: String(index),
  })), [report]);
  const pineMarkers = useMemo(() => {
    if (!report?.open) return [];
    const { entry, side } = report.open;
    const marker = report.markers.findLast((item) => item.t === entry.t && item.kind === (side === 1 ? 'buy' : 'sell'));
    return marker ? [marker] : [];
  }, [report]);
  const dirty = applied?.source !== source;
  function run() {
    try {
      const result = runPine(source, data.bars, session.interval);
      setApplied({ source, bars: data.bars, interval: session.interval, result });
      setError('');
      setStatus('');
      setLocated(undefined);
    } catch (error) {
      setStatus('');
      setError(error instanceof Error ? error.message : 'The script could not run.');
    }
  }
  function save() {
    if (!applied || !result || dirty) return;
    try {
      setSelected(savePine(result.title, applied.source));
      setStatus('Saved in this browser.');
    } catch {
      setStatus('Browser storage is unavailable. The script could not be saved.');
    }
  }
  function chart(includePine: boolean, markers?: Marker[], trades?: ChartTrade[], previews?: ChartPreview[]) {
    const mark = located?.window === window && includePine ? located : undefined;
    return (
      <StrategyChart
        key={window}
        data={data}
        session={session}
        catalog={catalog}
        historyMetadata={historyMetadata}
        pineLayer={includePine ? result?.layer : undefined}
        markers={markers}
        trades={trades}
        previews={previews}
        markedTime={mark?.time}
        markRevision={mark?.click}
        update={update}
        editWindow={editWindow}
      />
    );
  }
  return (
    <div className="strategy-workspace">
      <div className="strategy-mode" aria-label="Strategy authoring mode">
        <button aria-pressed={mode === 'pine'} onClick={() => setMode('pine')}>
          <Code2 size={16} /> Pine Script
        </button>
        <button aria-pressed={mode === 'rules'} onClick={() => setMode('rules')}>
          <Blocks size={16} /> Visual rules
        </button>
      </div>
      {mode === 'pine' ? (
        <>
          <div className="strategy-grid">
            {chart(true, pineMarkers, pineTrades)}
            <PineEditor
              source={source}
              setSource={(value) => {
                setSource(value);
                setSelected('');
                setError('');
                setStatus('');
              }}
              run={run}
              save={save}
              clear={() => {
                setApplied(undefined);
                setLocated(undefined);
                setError('');
                setStatus('');
              }}
              load={(value, id) => {
                setSource(value || pineExample);
                setSelected(id ?? '');
                setError('');
                setStatus('');
              }}
              selected={selected}
              title={result?.title}
              dirty={dirty}
              error={error || appliedState.error || ''}
              status={status}
            />
          </div>
          <PineReport
            report={result?.report}
            title={result?.title}
            session={session}
            currency={data.currency}
            bars={data.bars}
            onLocate={(time) => {
              setLocated((prev) => ({ window, time, click: (prev?.click ?? 0) + 1 }));
              document
                .getElementById('strategy-price-chart')
                ?.scrollIntoView({ block: 'nearest' });
            }}
          />
        </>
      ) : (
        <RulesBuilder
          key={window}
          data={data}
          session={session}
          idea={idea}
          validationEnabled={validationEnabled}
          renderChart={(trades, previews) => chart(false, undefined, trades, previews)}
        />
      )}
    </div>
  );
}
