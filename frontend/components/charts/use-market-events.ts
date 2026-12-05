'use client';
import { useEffect, useState } from 'react';
import type { MarketEvents } from '@/lib/research/studies';

const none: MarketEvents = { earnings: [], dividends: [], splits: [] };

/** Fetches event dates only while an active indicator is anchored to one. */
export function useMarketEvents(symbol: string, needed: boolean) {
  const [state, setState] = useState<{ symbol: string; events: MarketEvents; failed: boolean }>();
  const current = state?.symbol === symbol ? state : undefined;
  const loaded = !!current;
  useEffect(() => {
    if (!needed || loaded) return;
    const request = new AbortController();
    fetch('/api/chart/events?symbol=' + encodeURIComponent(symbol), { signal: request.signal, cache: 'no-store' })
      .then(async (response) => {
        if (!response.ok) throw new Error('Event dates are unavailable.');
        setState({ symbol, events: await response.json(), failed: false });
      })
      .catch(() => {
        if (!request.signal.aborted) setState({ symbol, events: none, failed: true });
      });
    return () => request.abort();
  }, [symbol, needed, loaded]);
  return { events: current?.events, failed: !!current?.failed };
}
