'use client';

import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { X } from 'lucide-react';
import { intervals } from '@/lib/market';
import {
  indicatorInputs, indicatorPlots, indicatorValues, inputEnabled, needsEvents, savedStyles,
  validInput, type IndicatorInput, type IndicatorPreferences, type InputValue, type PlotStyle,
} from '@/lib/research/chart-indicator';
import { plotTypes, type Layer, type PlotDash, type PlotType, type PlotWidth, type Study } from '@/lib/research/studies';

const tabs = ['Inputs', 'Style', 'Visibility'] as const;
type Tab = (typeof tabs)[number];
const typeNames: Record<PlotType, string> = {
  line: 'Line', stepline: 'Step line', area: 'Area', histogram: 'Histogram', columns: 'Columns', circles: 'Circles',
};

export default function IndicatorSettings({
  study, initial, describe, requestEvents, save, close,
}: {
  study: Study;
  initial?: IndicatorPreferences;
  describe: (value?: IndicatorPreferences) => Layer;
  requestEvents: () => void;
  save: (value: IndicatorPreferences) => void;
  close: () => void;
}) {
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState<Tab>('Inputs');
  const [draft, setDraft] = useState<IndicatorPreferences>(() => {
    try {
      return { ...initial, styles: savedStyles(describe(initial), initial?.styles) };
    } catch {
      return initial ?? {};
    }
  });
  // Number boxes keep what was typed, so "-" and "0." survive while editing.
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const fields = indicatorInputs(study);
  const values = indicatorValues(study, draft);
  const toggles = new Set(fields.map((field) => field.toggle));
  const groups = [...new Set(fields.map((field) => field.group ?? ''))];
  const selected = Array.isArray(draft.intervals) ? draft.intervals : intervals;
  // The style list follows the inputs, since inputs decide which plots exist.
  const inputsKey = JSON.stringify(draft.inputs);
  const plots = useMemo(() => {
    try {
      return indicatorPlots(describe({ inputs: JSON.parse(inputsKey ?? '{}') }));
    } catch {
      return [];
    }
  }, [describe, inputsKey]);
  const wantsEvents = needsEvents(study, draft);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  useEffect(() => {
    if (wantsEvents) requestEvents();
  }, [wantsEvents, requestEvents]);

  function selectTab(event: KeyboardEvent<HTMLButtonElement>, current: number) {
    const next = {
      ArrowRight: (current + 1) % tabs.length,
      ArrowLeft: (current + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setTab(tabs[next]);
    dialog.current?.querySelector<HTMLButtonElement>(`[data-tab-index="${next}"]`)?.focus();
  }

  function setInput(key: string, value: InputValue) {
    setDraft((current) => ({ ...current, inputs: { ...current.inputs, [key]: value } }));
    setError('');
  }

  function setStyle(key: string, change: PlotStyle) {
    setDraft((current) => ({
      ...current, styles: { ...current.styles, [key]: { ...current.styles?.[key], ...change } },
    }));
  }

  function control(field: IndicatorInput, disabled: boolean, name?: string, controlId?: string) {
    const raw = draft.inputs?.[field.key] ?? field.value;
    const common = { disabled, id: controlId, 'aria-label': name };
    if (field.options) {
      return (
        <select {...common} value={String(raw)} onChange={(event) => setInput(field.key, event.currentTarget.value)}>
          {field.options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      );
    }
    if (field.type === 'bool') {
      return <input {...common} type="checkbox" checked={raw === true}
        onChange={(event) => setInput(field.key, event.currentTarget.checked)} />;
    }
    if (field.type === 'color') {
      return <input {...common} type="color" value={String(raw)}
        onChange={(event) => setInput(field.key, event.currentTarget.value)} />;
    }
    if (typeof field.value === 'number') {
      return <input {...common} type="number" inputMode="decimal" min={field.min} max={field.max} step={field.step ?? 'any'}
        value={typed[field.key] ?? String(raw)}
        onChange={(event) => {
          const text = event.currentTarget.value;
          setTyped((current) => ({ ...current, [field.key]: text }));
          setInput(field.key, text.trim() === '' ? NaN : Number(text));
        }} />;
    }
    return <input {...common} type="text" maxLength={200} value={String(raw)}
      onChange={(event) => setInput(field.key, event.currentTarget.value)} />;
  }

  function row(field: IndicatorInput) {
    const toggle = fields.find((item) => item.key === field.toggle);
    const disabled = !inputEnabled(field, values) || (!!toggle && values[toggle.key] !== true);
    return (
      <div className="indicator-field" key={field.key} data-disabled={disabled || undefined}>
        {toggle ? (
          <label className="indicator-check">
            {control(toggle, !inputEnabled(toggle, values))}
            {toggle.label}
          </label>
        ) : <label htmlFor={`${id}-${field.key}`}>{field.label}</label>}
        <span className="indicator-control">
          {control(field, disabled, toggle ? field.label : undefined, toggle ? undefined : `${id}-${field.key}`)}
        </span>
        {field.help && <small className="indicator-help">{field.help}</small>}
      </div>
    );
  }

  function apply(event: FormEvent) {
    event.preventDefault();
    const inputs: IndicatorPreferences['inputs'] = {};
    for (const field of fields) {
      const value = draft.inputs?.[field.key];
      if (value === undefined || value === field.value) continue;
      if (!validInput(field, value)) {
        if (!inputEnabled(field, values)) continue;
        setTab('Inputs');
        const range = field.min !== undefined && field.max !== undefined ? ` from ${field.min} to ${field.max}` : '';
        setError(`Enter ${field.type === 'int' ? 'a whole number' : 'a valid value'}${range} for ${field.label}.`);
        return;
      }
      inputs[field.key] = value;
    }
    const value = { ...draft, inputs };
    try {
      describe(value);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not calculate this indicator.');
      return;
    }
    save(value);
    dialog.current?.close();
  }

  return (
    <dialog ref={dialog} className="indicator-settings" aria-labelledby={`${id}-title`} onClose={close}>
      <form className="dialog-inner" onSubmit={apply} noValidate>
        <div className="dialog-head">
          <h2 id={`${id}-title`}>{study.name}</h2>
          <button type="button" className="iconicon" aria-label="Close indicator settings" onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </div>
        <div className="indicator-tabs" role="tablist" aria-label="Indicator settings">
          {tabs.map((name, i) => (
            <button type="button" key={name} id={`${id}-tab-${i}`} data-tab-index={i}
              role="tab" aria-selected={tab === name} aria-controls={`${id}-panel`}
              tabIndex={tab === name ? 0 : -1} onClick={() => setTab(name)}
              onKeyDown={(event) => selectTab(event, i)}>
              {name}
            </button>
          ))}
        </div>
        <div className="indicator-panel" key={tab} id={`${id}-panel`}
          role="tabpanel" aria-labelledby={`${id}-tab-${tabs.indexOf(tab)}`}>
          {tab === 'Inputs' && (
            fields.length ? groups.map((group) => {
              const members = fields.filter((field) => (field.group ?? '') === group && !toggles.has(field.key));
              return group
                ? <fieldset className="indicator-group" key={group}><legend>{group}</legend>{members.map(row)}</fieldset>
                : <div key="main">{members.map(row)}</div>;
            }) : <p className="helper">This indicator has no configurable inputs.</p>
          )}
          {tab === 'Style' && (
            <>
              {plots.map((plot) => {
                const style = draft.styles?.[plot.key];
                return (
                  <div className="indicator-plot" key={plot.key}>
                    <label className="indicator-check">
                      <input type="checkbox" checked={!style?.hidden}
                        onChange={(event) => setStyle(plot.key, { hidden: !event.currentTarget.checked })} />
                      {plot.label}
                    </label>
                    <div className="indicator-plot-controls">
                      {plot.color !== undefined && (
                        <input type="color" aria-label={`${plot.label} color`}
                          title={plot.perCandle ? 'Choosing a color replaces the candle-by-candle coloring.' : undefined}
                          value={(style?.color ?? plot.color).slice(0, 7) || '#000000'}
                          onChange={(event) => setStyle(plot.key, { color: event.currentTarget.value })} />
                      )}
                      {plot.type && (
                        <select aria-label={`${plot.label} plot type`} value={style?.type ?? plot.type}
                          onChange={(event) => setStyle(plot.key, { type: event.currentTarget.value as PlotType })}>
                          {plotTypes.map((type) => <option key={type} value={type}>{typeNames[type]}</option>)}
                        </select>
                      )}
                      {plot.width !== undefined && (
                        <select aria-label={`${plot.label} line width`} value={style?.width ?? plot.width}
                          onChange={(event) => setStyle(plot.key, { width: Number(event.currentTarget.value) as PlotWidth })}>
                          {[1, 2, 3, 4].map((width) => <option key={width} value={width}>{width} px</option>)}
                        </select>
                      )}
                      {plot.line && plot.dash && (
                        <select aria-label={`${plot.label} line style`} value={style?.dash ?? plot.dash}
                          onChange={(event) => setStyle(plot.key, { dash: event.currentTarget.value as PlotDash })}>
                          <option value="solid">Solid</option>
                          <option value="dashed">Dashed</option>
                          <option value="dotted">Dotted</option>
                        </select>
                      )}
                      {plot.priceLabel !== undefined && (
                        <label className="indicator-check">
                          <input type="checkbox" aria-label={`${plot.label} value on price scale`}
                            checked={style?.priceLabel ?? plot.priceLabel}
                            onChange={(event) => setStyle(plot.key, { priceLabel: event.currentTarget.checked })} />
                          Scale value
                        </label>
                      )}
                    </div>
                  </div>
                );
              })}
              {!plots.length && <p className="helper">No plots are available for this indicator.</p>}
              {plots.some((plot) => plot.key.startsWith('trace:')) && (
                <div className="indicator-field">
                  <label htmlFor={`${id}-precision`}>Decimal places</label>
                  <span className="indicator-control">
                    <select id={`${id}-precision`} value={draft.precision ?? ''}
                      onChange={(event) => {
                        const text = event.currentTarget.value;
                        setDraft((current) => ({ ...current, precision: text === '' ? undefined : Number(text) }));
                      }}>
                      <option value="">Default</option>
                      {[0, 1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}</option>)}
                    </select>
                  </span>
                </div>
              )}
            </>
          )}
          {tab === 'Visibility' && (
            <fieldset className="indicator-timeframes">
              <legend>Show on timeframes</legend>
              <div className="indicator-timeframe-grid">
                {intervals.map((interval) => (
                  <label className="indicator-check" key={interval}>
                    <input type="checkbox" checked={selected.includes(interval)}
                      onChange={(event) => {
                        const enabled = event.currentTarget.checked;
                        setDraft((current) => ({
                          ...current,
                          intervals: intervals.filter((item) => item === interval ? enabled : selected.includes(item)),
                        }));
                      }} />
                    {interval === '1d' ? '1D' : interval === '1w' ? '1W' : interval}
                  </label>
                ))}
              </div>
              <div className="indicator-bulk">
                <button type="button" className="textlink"
                  onClick={() => setDraft((current) => ({ ...current, intervals: [...intervals] }))}>Select all</button>
                <button type="button" className="textlink"
                  onClick={() => setDraft((current) => ({ ...current, intervals: [] }))}>Clear</button>
              </div>
            </fieldset>
          )}
        </div>
        {error && <p className="indicator-error" role="alert">{error}</p>}
        <div className="indicator-actions">
          <button type="button" className="textlink" onClick={() => { setDraft({}); setTyped({}); setError(''); }}>Reset defaults</button>
          <button type="button" className="button" onClick={() => dialog.current?.close()}>Cancel</button>
          <button className="primary" type="submit">Apply</button>
        </div>
      </form>
    </dialog>
  );
}
