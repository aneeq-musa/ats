'use client';
import { useEffect, useRef, useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import JobProgress from './job-progress';
import { useInstruments, rememberInstrument } from '@/lib/instrument-list';
import Sidebar from './sidebar';
import dynamic from 'next/dynamic';
import {
  ArrowUpRight,
  ChevronRight,
  Layers3,
  PanelLeft,
  Search,
  X,
} from 'lucide-react';
import {
  isCalendar,
  minMarketDate,
  zone,
  parseSession,
  sessionQuery,
  type Session,
  type ChartData,
} from '@/lib/market';
import { modules, type ModuleId } from '@/modules/registry';
import Workbench from '@/modules/workbench/workbench';
import type { HistoryMetadata } from '@/lib/chart-history';
import type { Study } from '@/lib/research/studies';
const Strategy = dynamic(() => import('@/modules/strategy/builder'));
const Validation = dynamic(() => import('@/modules/validation/validation'));
type Props = {
  tool: ModuleId;
  catalog: Study[];
  session: Session;
  initial?: ChartData;
  historyMetadata: HistoryMetadata;
  enabled: ModuleId[];
  invalid: boolean;
  idea: string;
  versionId: string;
};
export default function Terminal({
  tool,
  catalog,
  session: s,
  initial,
  historyMetadata,
  enabled,
  invalid,
  idea,
  versionId,
}: Props) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [mobile, setMobile] = useState(false);
  const [dialog, setDialog] = useState<'search' | 'session' | null>(null);
  const calendarForm = isCalendar(s.interval);
  const [fullDay, setFullDay] = useState(false);
  const [term, setTerm] = useState('');
  const [formError, setFormError] = useState('');
  const ref = useRef<HTMLDialogElement>(null);
  const instruments = useInstruments();
  useEffect(() => {
    if (initial?.exchange) rememberInstrument(s.symbol, initial.name);
  }, [s.symbol, initial]);
  const meta = modules[tool];
  function update(next: Partial<Session>) {
    setMobile(false);
    setDialog(null);
    const query = new URLSearchParams(sessionQuery({ ...s, ...next }));
    if (tool === 'strategy' && idea) query.set('idea', idea);
    start(() => router.push(meta.path + '?' + query, { scroll: false }));
  }
  function open(d: 'search' | 'session') {
    setTerm('');
    setFormError('');
    setFullDay(s.span === 'day');
    setDialog(d);
  }
  useEffect(() => {
    if (dialog && !ref.current?.open) ref.current?.showModal();
    else if (!dialog && ref.current?.open) ref.current.close();
  }, [dialog]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobile(false);
      if (tool !== 'validation' && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setTerm('');
        setDialog('search');
      }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [tool]);
  function search(symbol: string) {
    const value = symbol.trim().toUpperCase();
    if (!/^[A-Z][A-Z0-9.-]{0,9}$/.test(value)) {
      setFormError('Enter a ticker of up to ten characters.');
      return;
    }
    rememberInstrument(value);
    update({ symbol: value });
  }
  return (
    <div className="terminal">
      {mobile && (
        <button className="scrim" aria-label="Close navigation" onClick={() => setMobile(false)} />
      )}
      <Sidebar
        shown={mobile}
        tool={tool}
        session={s}
        enabled={enabled}
        instruments={instruments}
        close={() => setMobile(false)}
        search={() => open('search')}
        select={(symbol) => update({ symbol })}
      />
      <main>
        <header className="topbar">
          <div className="crumb">
            <button
              className="mobile-toggle iconicon"
              onClick={() => setMobile(!mobile)}
              aria-label="Open navigation"
            >
              <PanelLeft size={20} />
            </button>
            <Layers3 size={15} />
            <span>Workspace</span>
            <ChevronRight size={13} />
            <strong>{tool === 'workbench' ? 'Workbench' : meta.label}</strong>
          </div>
          {tool !== 'validation' && (
            <button className="searchbtn" onClick={() => open('search')}>
              <Search size={15} />
              <span>Find instrument</span>
              <kbd>⌘ K</kbd>
            </button>
          )}
        </header>
        <div className="maincontent" aria-busy={pending}>
          <div className="heading">
            <div>
              <h1>{meta.label}</h1>
              <p>{meta.description}</p>
            </div>
          </div>
          {invalid && (
            <p className="notice">
              The requested session was invalid. Showing the default research window.
            </p>
          )}
          {pending && (
            <div className="loadingline" role="status">
              Loading market data…
            </div>
          )}
          {!!initial?.jobs?.length && (
            <JobProgress key={sessionQuery(s) + initial.jobs.join(',')} ids={initial.jobs} />
          )}
          {tool === 'workbench' && initial ? (
            <Workbench
              key={sessionQuery(s)}
              data={initial}
              historyMetadata={historyMetadata}
              session={s}
              update={update}
              refresh={() => start(() => router.refresh())}
              builderEnabled={enabled.includes('strategy')}
              catalog={catalog}
              editWindow={() => open('session')}
            />
          ) : tool === 'strategy' && initial ? (
            <Strategy
              key={idea}
              catalog={catalog}
              update={update}
              editWindow={() => open('session')}
              data={initial}
              historyMetadata={historyMetadata}
              session={s}
              idea={idea}
              validationEnabled={enabled.includes('validation')}
            />
          ) : (
            <Validation
              key={sessionQuery(s)}
              session={s}
              preferredId={versionId}
              builderEnabled={enabled.includes('strategy')}
            />
          )}
        </div>
      </main>
      <dialog
        ref={ref}
        aria-labelledby="terminal-dialog-title"
        onCancel={() => setDialog(null)}
        onClose={() => setDialog(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setDialog(null);
        }}
      >
        {dialog && (
          <div className="dialog-inner">
            <div className="dialog-head">
              <h2 id="terminal-dialog-title">{dialog === 'search' ? 'Find instrument' : 'Go to date'}</h2>
              <button
                className="iconicon"
                aria-label="Close dialog"
                onClick={() => setDialog(null)}
              >
                <X size={18} />
              </button>
            </div>
            {dialog === 'search' ? (
              <>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    search(term);
                  }}
                >
                  <label htmlFor="symbol">Ticker symbol</label>
                  <div className="searchform">
                    <input
                      autoFocus
                      id="symbol"
                      placeholder="Enter a ticker, e.g. AAPL"
                      value={term}
                      onChange={(e) => setTerm(e.target.value)}
                    />
                    <button className="primary">Open</button>
                  </div>
                </form>
                <div className="lookup">
                  {instruments
                    .filter(([symbol, name]) =>
                      (symbol + ' ' + name).toLowerCase().includes(term.trim().toLowerCase()),
                    )
                    .map(([symbol, name, color]) => (
                      <button key={symbol} onClick={() => search(symbol)}>
                        <span className={'monogram ' + color}>{symbol[0]}</span>
                        <b>{symbol}</b>
                        <span>{name}</span>
                        <ArrowUpRight size={15} />
                      </button>
                    ))}
                </div>
              </>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  const value: Session = {
                    ...s,
                    date: String(f.get('date')),
                    time: String(f.get('time') || '09:30'),
                    from: f.get('date') === s.date ? s.from : undefined,
                    span: !calendarForm && fullDay && s.interval !== '2s' ? 'day' : undefined,
                  };
                  if (!parseSession(new URLSearchParams(sessionQuery(value)))) {
                    setFormError('Choose a valid trading date and time.');
                    return;
                  }
                  update(value);
                }}
              >
                <label htmlFor="date">Date</label>
                <input
                  id="date"
                  name="date"
                  type="date"
                  min={minMarketDate}
                  max={new Date().toLocaleDateString('en-CA', { timeZone: zone })}
                  defaultValue={s.date}
                  required
                />
                {!calendarForm && s.interval !== '2s' && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={fullDay}
                      onChange={(e) => setFullDay(e.target.checked)}
                    />
                    Full regular trading session
                  </label>
                )}
                {!calendarForm && (!fullDay || s.interval === '2s') && (
                  <>
                    <label htmlFor="time">Window start · Eastern time</label>
                    <input
                      id="time"
                      name="time"
                      type="time"
                      min="09:30"
                      max="15:59"
                      defaultValue={s.time}
                      required
                    />
                  </>
                )}
                <p className="helper">
                  {calendarForm
                    ? 'The chart opens around this date. Pan left for earlier candles.'
                    : s.interval === '2s'
                      ? 'Shows one minute of trades in two-second candles.'
                      : fullDay
                        ? 'Shows the available regular session from 09:30 ET.'
                        : 'Shows up to one hour from the selected start time.'}
                </p>
                <button className="primary">Go to date</button>
              </form>
            )}
            {formError && (
              <p role="alert" className="notice">
                {formError}
              </p>
            )}
          </div>
        )}
      </dialog>
    </div>
  );
}
