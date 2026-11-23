'use client';
import { Code2, Play, Save, X } from 'lucide-react';
import { useRef } from 'react';
import { usePineLibrary } from '@/lib/research/pine-library';

export default function PineEditor({
  source,
  setSource,
  run,
  save,
  clear,
  load,
  selected,
  status,
  error,
  title,
  dirty,
}: {
  source: string;
  setSource: (source: string) => void;
  run: () => void;
  save: () => void;
  clear: () => void;
  load: (source: string, id?: string) => void;
  selected: string;
  status: string;
  error: string;
  title?: string;
  dirty: boolean;
}) {
  const library = usePineLibrary();
  const gutter = useRef<HTMLDivElement>(null);
  const lines = source.split('\n').length;
  return (
    <section className="card pine-editor" aria-labelledby="pine-editor">
      <div className="cardhead">
        <h2 id="pine-editor">
          <Code2 size={17} /> Pine editor
        </h2>
        <button className="textlink" onClick={() => load('')}>
          Load example
        </button>
      </div>
      {library.length > 0 && (
        <div className="pine-library">
          <select
            aria-label="Open saved Pine script"
            value={selected}
            onChange={(e) => {
              const script = library.find((item) => item.id === e.target.value);
              if (script) load(script.source, script.id);
            }}
          >
            <option value="">Open saved script</option>
            {library.map((script) => (
              <option key={script.id} value={script.id}>
                {script.title} ·{' '}
                {new Date(script.saved).toLocaleString([], {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                })}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="pine-input">
        <div aria-hidden="true" className="pine-gutter" ref={gutter}>
          {Array.from({ length: lines }, (_, i) => i + 1).join('\n')}
        </div>
        <textarea
          aria-label="Pine Script source"
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          wrap="off"
          maxLength={20000}
          placeholder={'//@version=6\n// Paste an indicator or strategy here'}
          value={source}
          onChange={(e) => setSource(e.target.value)}
          onScroll={(e) => {
            if (gutter.current) gutter.current.scrollTop = e.currentTarget.scrollTop;
          }}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
              e.preventDefault();
              if (source.trim()) run();
            }
          }}
        />
      </div>
      <div className="pine-actions">
        <button className="primary" onClick={run} disabled={!source.trim()}>
          <Play size={15} /> Run on chart
        </button>
        <button className="button" onClick={save} disabled={!title || dirty || !!error}>
          <Save size={15} /> Save script
        </button>
      </div>
      <div className="pine-editor-status" aria-live="polite">
        {error && <p className="pine-error">{error}</p>}
        {title && (
          <div className="pine-applied">
            <span>
              <i />
              {title}
              {dirty ? ' · Changes pending' : ' · On chart'}
            </span>
            <button
              className="iconicon"
              onClick={clear}
              aria-label="Remove Pine script from chart"
            >
              <X size={14} />
            </button>
          </div>
        )}
        {status && <p className="helper">{status}</p>}
      </div>
      <details className="pine-support">
        <summary>Pine support</summary>
        <p>
          Paste Pine v5 or v6 with plots, input defaults, and common <code>ta.*</code>{' '}
          functions. Strategies support market entries and closes, filled at the next candle’s
          open by default.
        </p>
        <p>
          Imports, drawings, loops, multi-timeframe data, and stop or limit orders are outside
          the supported subset. Saved scripts stay in this browser.
        </p>
      </details>
    </section>
  );
}
