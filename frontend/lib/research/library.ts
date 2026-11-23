'use client';
import { useSyncExternalStore } from 'react';
import { parseSession } from '@/lib/market';
import { validRules, type Version } from './rules';
const prefix = 'ats.strategy.v1.';
let cache: Version[] = [];
let previous = '';
const empty: Version[] = [];
function valid(v: Version) {
  return (
    v &&
    typeof v.id === 'string' &&
    typeof v.name === 'string' &&
    typeof v.saved === 'string' &&
    v.session &&
    !!parseSession(new URLSearchParams(v.session)) &&
    validRules(v.rules)
  );
}
function read(): Version[] {
  try {
    const keys = Object.keys(localStorage)
      .filter((k) => k.startsWith(prefix))
      .sort();
    const raw = keys.map((k) => localStorage.getItem(k));
    const fingerprint = JSON.stringify(raw);
    if (fingerprint !== previous) {
      cache = raw.flatMap((item) => {
        try {
          const v = JSON.parse(item || 'null');
          return valid(v) ? [v] : [];
        } catch {
          return [];
        }
      });
      cache.sort((a, b) => b.saved.localeCompare(a.saved));
      previous = fingerprint;
    }
    return cache;
  } catch {
    return empty;
  }
}
function subscribe(cb: () => void) {
  window.addEventListener('storage', cb);
  window.addEventListener('ats-library', cb);
  return () => {
    window.removeEventListener('storage', cb);
    window.removeEventListener('ats-library', cb);
  };
}
export function useLibrary() {
  return useSyncExternalStore(subscribe, read, () => empty);
}
export function saveVersion(v: Version) {
  localStorage.setItem(prefix + v.id, JSON.stringify(v));
  window.dispatchEvent(new Event('ats-library'));
}
