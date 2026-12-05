'use client';
import { useId, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { ChevronDown, Settings2, SlidersHorizontal, Search, X } from 'lucide-react';
import {
  calculateIndicator, indicatorSummary, indicatorVisible, needsEvents, styleIndicator,
  type IndicatorPreferences,
} from '@/lib/research/chart-indicator';
import type { Layer, Study } from '@/lib/research/studies';
import type { Bar, Interval } from '@/lib/market';
import IndicatorSettings from './indicator-settings';
import { useMarketEvents } from './use-market-events';

const storageKey = 'ats.chart.studies';
const preferencesKey = 'ats.chart.study-settings';
const changeEvent = 'ats-chart-studies';
type Notice = { id: string; name: string; message: string };
let fallback: string | null = null;
let preferencesFallback: string | null = null;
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
function preferencesSnapshot() {
  try {
    return preferencesFallback ?? localStorage.getItem(preferencesKey);
  } catch {
    return preferencesFallback;
  }
}

function parsePreferences(raw: string | null): Record<string, IndicatorPreferences> {
  try {
    const value = JSON.parse(raw ?? '{}');
    if (value && typeof value === 'object' && !Array.isArray(value)) return value;
  } catch {
    // A damaged browser preference can be replaced by the next save.
  }
  return {};
}

export function useStudies(catalog: Study[], bars: Bar[], interval: Interval, symbol: string) {
  const raw = useSyncExternalStore(subscribe, snapshot, () => null);
  const rawPreferences = useSyncExternalStore(subscribe, preferencesSnapshot, () => null);
  const preferences = useMemo(() => parsePreferences(rawPreferences), [rawPreferences]);
  const active = useMemo(() => {
    if (raw === null) return catalog.filter((study) => study.defaultVisible);
    try {
      const list: unknown = JSON.parse(raw);
      return Array.isArray(list) ? catalog.filter((entry) => list.includes(entry.id)) : [];
    } catch {
      return [];
    }
  }, [catalog, raw]);
  const anchored = active.some((study) => needsEvents(study, preferences[study.id]));
  const [previewAnchored, setPreviewAnchored] = useState(false);
  const { events, failed } = useMarketEvents(symbol, anchored || previewAnchored);
  const { layers, errors, warnings } = useMemo(() => {
    const layers: Layer[] = [];
    const errors: Notice[] = [];
    const warnings: Notice[] = [];
    for (const study of active) {
      const saved = preferences[study.id];
      if (!indicatorVisible(saved, interval)) continue;
      const notice = (message: string) => ({ id: study.id, name: study.name, message });
      try {
        const layer = styleIndicator(
          calculateIndicator(study, bars, interval, saved, { events }), saved?.styles, saved?.precision,
        );
        layers.push(layer);
        for (const message of layer.warnings ?? []) warnings.push(notice(message));
        if (failed && needsEvents(study, saved)) warnings.push(notice('Event dates could not be loaded.'));
      } catch (error) {
        errors.push(notice(error instanceof Error ? error.message : 'Calculation failed.'));
      }
    }
    return { layers, errors, warnings };
  }, [active, bars, interval, preferences, events, failed]);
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
  function save(study: Study, value: IndicatorPreferences) {
    const current = parsePreferences(preferencesSnapshot());
    const next = JSON.stringify({ ...current, [study.id]: value });
    try {
      localStorage.setItem(preferencesKey, next);
      preferencesFallback = null;
    } catch {
      preferencesFallback = next;
    }
    dispatchEvent(new Event(changeEvent));
  }
  const settings = {
    preferences, save, interval, warnings,
    describe(study: Study, value?: IndicatorPreferences) {
      return calculateIndicator(
        study,
        bars.length ? bars : [{ t: 0, open: 1, high: 1, low: 1, close: 1, volume: 1, partial: false }],
        interval,
        value,
        { events },
      );
    },
    requestEvents: () => setPreviewAnchored(true),
  };
  return { active, layers, errors, toggle, setStudies, settings };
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
  // Sections follow the categories stored with the indicators, in catalog order.
  const groups = [...new Set(filtered.map((study) => study.group))].map((title) => ({
    title, items: filtered.filter((study) => study.group === title),
  }));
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
            {groups.map(({ title, items }) => (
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
                      <small>{[item.short, indicatorSummary(item)].filter(Boolean).join(' · ')}</small>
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
                  : 'No indicators available.'}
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
  errors,
  settings,
  toggle,
}: {
  active: Study[];
  errors: ReturnType<typeof useStudies>['errors'];
  settings: ReturnType<typeof useStudies>['settings'];
  toggle: (id: string) => void;
}) {
  const [editing, setEditing] = useState<Study>();
  if (!active.length) return null;
  return (
    <div className="study-chips" aria-label="Active indicators">
      {active.map((study) => {
        const saved = settings.preferences[study.id];
        const summary = indicatorSummary(study, saved);
        const visible = indicatorVisible(saved, settings.interval);
        return (
          <span className="study-chip" key={study.id} data-hidden={!visible || undefined}>
            <button
              type="button"
              onClick={() => setEditing(study)}
              aria-label={`Settings for ${study.name}`}
              title={visible ? study.name : `${study.name} · hidden on this timeframe`}
              aria-haspopup="dialog"
            >
              <i style={{ background: study.color }} /> {study.short}
              {summary && ` ${summary}`}
              <Settings2 size={13} aria-hidden="true" />
            </button>
            <button type="button" onClick={() => toggle(study.id)} aria-label={`Remove ${study.name}`}>
              <X size={12} aria-hidden="true" />
            </button>
          </span>
        );
      })}
      {editing && (
        <IndicatorSettings
          key={editing.id}
          study={editing}
          initial={settings.preferences[editing.id]}
          describe={(value) => settings.describe(editing, value)}
          requestEvents={settings.requestEvents}
          save={(value) => settings.save(editing, value)}
          close={() => setEditing(undefined)}
        />
      )}
      {(errors.length > 0 || settings.warnings.length > 0) && (
        <div className="study-notices" role="status">
          {errors.map(({ id, name, message }) => (
            <p className="helper" key={id}>{name} could not be plotted. {message}</p>
          ))}
          {settings.warnings.map(({ id, name, message }) => (
            <p className="helper" key={id + message}>{name}: {message}</p>
          ))}
        </div>
      )}
    </div>
  );
}
