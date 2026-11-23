'use client';
import { useSyncExternalStore } from 'react';

type Script = { id: string; title: string; source: string; saved: string };
const key = 'ats.pine.strategies.v1';
const empty: Script[] = [];
let cache = empty,
  fingerprint: string | null = null;
function read() {
  try {
    const raw = localStorage.getItem(key);
    if (raw !== fingerprint) {
      const stored: unknown = JSON.parse(raw ?? '[]');
      cache = Array.isArray(stored)
        ? stored.filter(
            (item): item is Script =>
              item &&
              ['id', 'title', 'source', 'saved'].every(
                (field) => typeof item[field] === 'string',
              ) &&
              item.source.length <= 20000,
          )
        : empty;
      fingerprint = raw;
    }
    return cache;
  } catch {
    return empty;
  }
}
function subscribe(update: () => void) {
  addEventListener('storage', update);
  addEventListener(key, update);
  return () => {
    removeEventListener('storage', update);
    removeEventListener(key, update);
  };
}
export function usePineLibrary() {
  return useSyncExternalStore(subscribe, read, () => empty);
}
export function savePine(title: string, source: string) {
  const scripts = read();
  const previous = scripts.find((script) => script.source === source);
  const script = {
    id: previous?.id ?? crypto.randomUUID(),
    title,
    source,
    saved: new Date().toISOString(),
  };
  localStorage.setItem(
    key,
    JSON.stringify([script, ...scripts.filter((item) => item.id !== script.id)]),
  );
  dispatchEvent(new Event(key));
  return script.id;
}
