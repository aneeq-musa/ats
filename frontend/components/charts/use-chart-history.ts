'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { historyCursor, olderWindow, prependBars, type HistoryMetadata } from '@/lib/chart-history';
import { sessionQuery, type ChartData, type Session } from '@/lib/market';
import type { History } from './chart-data';

export function useChartHistory(initial: ChartData, session: Session, metadata: HistoryMetadata) {
  const controller = useRef<AbortController | null>(null);
  const completedBefore = useRef<string | null>(null);
  const [pages, setPages] = useState<ChartData>();
  const [next, setNext] = useState<string | null>();
  const [pageMetadata, setPageMetadata] = useState<HistoryMetadata>();
  const [status, setStatus] = useState<'idle' | 'loading' | 'error'>('idle');
  const opening = initial.bars[0];
  const before = next === undefined && opening ? historyCursor(opening, session.interval) : next;
  const available = !!before && olderWindow(session, before) !== null;
  const data = useMemo(() => {
    if (!pages) return initial;
    const sources = new Map([...initial.sources, ...pages.sources].map((item) => [JSON.stringify(item), item]));
    return {
      ...initial,
      bars: prependBars(initial.bars, pages.bars),
      sources: [...sources.values()],
      status: initial.status === 'COMPLETE' ? pages.status : initial.status,
      warnings: [...new Set([...initial.warnings, ...pages.warnings])],
    };
  }, [initial, pages]);

  useEffect(() => () => controller.current?.abort(), []);

  async function loadOlder() {
    if (!before || !available || controller.current || completedBefore.current === before) return;
    const request = new AbortController();
    controller.current = request;
    setStatus('loading');
    try {
      const params = sessionQuery(session);
      const response = await fetch('/api/chart/history?' + params + '&before=' + encodeURIComponent(before), {
        signal: request.signal,
        cache: 'no-store',
      });
      if (!response.ok) throw new Error('Older candles unavailable');
      const page: ChartData & { next?: string; metadata: HistoryMetadata } = await response.json();
      if (request.signal.aborted) return;
      completedBefore.current = before;
      setPages((current) => current ? {
        ...page,
        bars: prependBars(current.bars, page.bars),
        sources: [...current.sources, ...page.sources],
        status: current.status === 'COMPLETE' ? page.status : current.status,
        warnings: [...new Set([...current.warnings, ...page.warnings])],
      } : page);
      setPageMetadata((current) => ({ ...current, ...page.metadata }));
      setNext(page.next ?? null);
      setStatus('idle');
    } catch {
      if (!request.signal.aborted) setStatus('error');
    } finally {
      if (controller.current === request) controller.current = null;
    }
  }

  const history: History = {
    state: available ? status : 'complete',
    loadOlder,
    oldestStored: pageMetadata?.oldestStored ?? metadata.oldestStored,
    coverageStart: pageMetadata?.coverageStart ?? metadata.coverageStart,
  };
  return { data, history };
}
