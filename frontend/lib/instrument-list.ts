'use client';
import { useSyncExternalStore } from 'react';
import { instruments } from './market';

const prefix = 'ats.instrument.';
const added = new Map<string, string>();
const symbolPattern = /^[A-Z][A-Z0-9.-]{0,9}$/;
export function rememberInstrument(symbol: string, name?: string) {
  if (!symbolPattern.test(symbol) || instruments.some(([ticker]) => ticker === symbol)) return;
  let label = name || added.get(symbol) || '';
  try {
    label ||= localStorage.getItem(prefix + symbol) || '';
    localStorage.setItem(prefix + symbol, label);
  } catch {
    /* Keep the instrument available for this visit when storage is disabled. */
  }
  added.set(symbol, label);
  window.dispatchEvent(new Event('ats-instruments'));
}
function snapshot() {
  const list = new Map(added);
  try {
    for (const key of Object.keys(localStorage)) {
      const ticker = key.slice(prefix.length);
      if (key.startsWith(prefix) && symbolPattern.test(ticker))
        list.set(ticker, localStorage.getItem(key) || '');
    }
  } catch {
    /* The in-memory list still works. */
  }
  return JSON.stringify([...list].sort(([a], [b]) => a.localeCompare(b)));
}
function subscribe(cb: () => void) {
  window.addEventListener('storage', cb);
  window.addEventListener('ats-instruments', cb);
  return () => {
    window.removeEventListener('storage', cb);
    window.removeEventListener('ats-instruments', cb);
  };
}
export function useInstruments() {
  const raw = useSyncExternalStore(subscribe, snapshot, () => '[]');
  const extra: [string, string][] = JSON.parse(raw);
  return [
    ...instruments,
    ...extra.map(([ticker, name]) => [ticker, name || 'Saved instrument', 'custom'] as const),
  ];
}
