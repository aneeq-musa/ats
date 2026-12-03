'use client';
import { useId, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ChevronDown, SlidersHorizontal, Search, X } from 'lucide-react';
import { buildStudy, type Study } from '@/lib/research/studies';
import type { Bar, Interval } from '@/lib/market';

const storageKey = 'ats.chart.studies';
const changeEvent = 'ats-chart-studies';
let fallback: string | null = null;
function snapshot() {
  try {
    return fallback ?? localStorage.getItem(storageKey);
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
  const raw = useSyncExternalStore(subscribe, snapshot, () => null);
  const active = useMemo(() => {
    if (raw === null) return catalog.filter((study) => study.defaultVisible);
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
  function setStudies(ids: string[]) {
    const selection = JSON.stringify(ids);
    try {
      localStorage.setItem(storageKey, selection);
      fallback = null;
    } catch {
      fallback = selection;
    }
    dispatchEvent(new Event(changeEvent));
  }
  function toggle(id: string) {
    const next = active.map((item) => item.id);
    setStudies(next.includes(id) ? next.filter((value) => value !== id) : [...next, id]);
  }
  return { active, layers, toggle, setStudies };
}

export default function StudyPicker({
  catalog,
  active,
  toggle,
  setStudies,
}: {
  catalog: Study[];
  active: Study[];
  toggle: (id: string) => void;
  setStudies: (ids: string[]) => void;
}) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const [filter, setFilter] = useState('');
  const query = filter.trim().toLowerCase();
  const filtered = catalog.filter((s) =>
    [s.name, s.short, s.group].some((field) => field.toLowerCase().includes(query)),
  );
  const groups = [
    { title: 'Indicators', items: filtered.filter((study) => study.group !== 'Chart layers') },
    { title: 'Chart layers', items: filtered.filter((study) => study.group === 'Chart layers') },
  ];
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
        aria-labelledby={titleId}
        onClick={(e) => {
          if (e.target === e.currentTarget) dialog.current?.close();
        }}
      >
        <div className="dialog-inner">
          <div className="dialog-head">
            <h2 id={titleId}>Indicators</h2>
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
            {groups.map(({ title, items }) => items.length > 0 && (
              <fieldset className="study-group" key={title}>
                <legend>{title}</legend>
                {items.map((item) => (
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
              </fieldset>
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
            <div className="study-bulk">
              <button type="button" className="textlink" onClick={() => setStudies([])}>Hide all</button>
              <button type="button" className="textlink" onClick={() => setStudies(catalog.map(({ id }) => id))}>Show all</button>
              <button type="button" className="textlink" onClick={() => setStudies(catalog.filter((study) => study.defaultVisible).map(({ id }) => id))}>Reset</button>
            </div>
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
          {study.length && !['profile', 'fib', 'fibonacci-levels'].includes(study.study)
            ? ` ${study.length}`
            : ''}{' '}
          <X size={12} />
        </button>
      ))}
    </div>
  );
}
