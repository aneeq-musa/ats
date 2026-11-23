'use client';
import { useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ChevronDown, SlidersHorizontal, Search, X } from 'lucide-react';
import { buildStudy, type Study } from '@/lib/research/studies';
import type { Bar, Interval } from '@/lib/market';

const storageKey = 'ats.chart.studies';
const changeEvent = 'ats-chart-studies';
let fallback = '[]';
function snapshot() {
  try {
    return localStorage.getItem(storageKey) ?? '[]';
  } catch {
    return fallback;
  }
}
function subscribe(update: () => void) {
  addEventListener('storage', update);
  addEventListener(changeEvent, update);
  return () => {
    removeEventListener('storage', update);
    removeEventListener(changeEvent, update);
  };
}

export function useStudies(catalog: Study[], bars: Bar[], interval: Interval) {
  const raw = useSyncExternalStore(subscribe, snapshot, () => '[]');
  const active = useMemo(() => {
    try {
      const list: unknown = JSON.parse(raw);
      return Array.isArray(list) ? catalog.filter((entry) => list.includes(entry.id)) : [];
    } catch {
      return [];
    }
  }, [catalog, raw]);
  const layers = useMemo(
    () => active.map((study) => buildStudy(study, bars, interval)),
    [active, bars, interval],
  );
  function toggle(id: string) {
    const next = active.map((item) => item.id);
    fallback = JSON.stringify(
      next.includes(id) ? next.filter((value) => value !== id) : [...next, id],
    );
    try {
      localStorage.setItem(storageKey, fallback);
    } catch {
      /* Keep the selection in memory. */
    }
    dispatchEvent(new Event(changeEvent));
  }
  return { active, layers, toggle };
}

export default function StudyPicker({
  catalog,
  active,
  toggle,
}: {
  catalog: Study[];
  active: Study[];
  toggle: (id: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [filter, setFilter] = useState('');
  const query = filter.trim().toLowerCase();
  const filtered = catalog.filter((s) =>
    [s.name, s.short, s.group].some((field) => field.toLowerCase().includes(query)),
  );
  return (
    <>
      <button
        className="button study-button"
        aria-haspopup="dialog"
        onClick={() => {
          setFilter('');
          dialog.current?.showModal();
        }}
      >
        <SlidersHorizontal size={15} /> Indicators{' '}
        {active.length > 0 && <b>{active.length}</b>} <ChevronDown size={14} />
      </button>
      <dialog
        className="study-dialog"
        ref={dialog}
        aria-labelledby="study-title"
        onClick={(e) => {
          if (e.target === e.currentTarget) dialog.current?.close();
        }}
      >
        <div className="dialog-inner">
          <div className="dialog-head">
            <h2 id="study-title">Indicators</h2>
            <button
              className="iconicon"
              aria-label="Close indicators"
              onClick={() => dialog.current?.close()}
            >
              <X size={17} />
            </button>
          </div>
          <label className="study-search">
            <Search size={16} />
            <input
              autoFocus
              type="search"
              aria-label="Search indicators"
              placeholder="Search name or abbreviation"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </label>
          <div className="study-options">
            {filtered.map((item) => (
              <label key={item.id}>
                <input
                  type="checkbox"
                  checked={active.some((s) => s.id === item.id)}
                  onChange={() => toggle(item.id)}
                />
                <span>
                  <strong>{item.name}</strong>
                  <small>
                    {item.short}
                    {item.length
                      ? ` · ${item.length} ${item.study === 'profile' ? 'bins' : 'bars'}`
                      : ''}{' '}
                    · {item.group}
                  </small>
                </span>
                <i style={{ background: item.color }} />
              </label>
            ))}
            {!filtered.length && (
              <p className="helper">
                {catalog.length
                  ? 'No indicators match your search.'
                  : 'Indicator catalog unavailable.'}
              </p>
            )}
          </div>
          <div className="study-footer">
            <span>{active.length} selected</span>
            <button className="primary" onClick={() => dialog.current?.close()}>
              Done
            </button>
          </div>
        </div>
      </dialog>
    </>
  );
}

export function StudyChips({
  active,
  toggle,
}: {
  active: Study[];
  toggle: (id: string) => void;
}) {
  if (!active.length) return null;
  return (
    <div className="study-chips" aria-label="Active indicators">
      {active.map((study) => (
        <button
          key={study.id}
          className="study-chip"
          onClick={() => toggle(study.id)}
          aria-label={`Remove ${study.name}`}
          title={study.name}
        >
          <i style={{ background: study.color }} /> {study.short}
          {study.length && !['profile', 'fib'].includes(study.study)
            ? ` ${study.length}`
            : ''}{' '}
          <X size={12} />
        </button>
      ))}
    </div>
  );
}
