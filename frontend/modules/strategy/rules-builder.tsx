'use client';
import { useMemo, useState, type ReactNode } from 'react';
import type { ChartPreview, ChartTrade } from '@/components/charts/chart-data';
import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import { dateLabel, isCalendar, sessionQuery, type ChartData, type Session } from '@/lib/market';
import {
  evaluate,
  validRules,
  ruleExitLevels,
  defaultCondition,
  initialRules,
  setups,
  walkthrough,
  type Rules,
  type Version,
} from '@/lib/research/rules';
import { saveVersion, useLibrary } from '@/lib/research/library';
import { Conditions, Execution } from './rule-controls';
import Preview from './preview';
export default function RulesBuilder({
  data,
  session,
  idea,
  validationEnabled,
  renderChart,
}: {
  data: ChartData;
  session: Session;
  idea: string;
  validationEnabled: boolean;
  renderChart: (trades: ChartTrade[], previews: ChartPreview[]) => ReactNode;
}) {
  const initial: Rules['trigger'] =
    idea !== 'custom' && Object.hasOwn(setups, idea) ? (idea as Rules['trigger']) : 'breakout';
  const [rules, setRules] = useState<Rules>({ ...initialRules, trigger: initial });
  const [name, setName] = useState<string>(setups[initial].name);
  const [feedback, setFeedback] = useState(''),
    [saved, setSaved] = useState('');
  const versions = useLibrary(),
    valid = validRules(rules);
  const examples = useMemo(() =>
    !isCalendar(session.interval) && valid ? evaluate(data.bars, session.interval, rules) : [],
  [data.bars, session.interval, rules, valid]);
  const { trades, previews } = useMemo(() => {
    const trades: ChartTrade[] = [];
    const previews: ChartPreview[] = [];
    for (const { t, trade } of examples) {
      if (!trade || trade.exitTime === undefined) continue;
      const levels = ruleExitLevels(trade.entry, rules);
      trades.push({
        id: String(t), side: 1,
        entry: { t: trade.barTime, price: trade.entry },
        exit: { t: trade.exitTime, price: trade.exit },
        outcome: trade.exitReason === 'Stop loss' ? 'stop' : trade.exitReason === 'Profit target' ? 'target' : undefined,
        ...levels,
      });
      if (levels.stop !== undefined || levels.target !== undefined) previews.push({ t, entry: trade.entry, ...levels });
    }
    return { trades, previews };
  }, [examples, rules]);
  const eligible = examples.filter((e) => e.baseline !== undefined).length;
  const passed = examples.filter((e) => e.state === 'Passed').length;
  const validationLink = (v: Version) =>
    '/validation?' + sessionQuery(v.session) + '&version=' + v.id;
  const savedVersion = versions.find((v) => v.id === saved);
  function change(next: Rules) {
    setRules(next);
    setSaved('');
    setFeedback('');
  }
  function save() {
    if (!name.trim() || !valid || isCalendar(session.interval)) return;
    const version: Version = {
      id: crypto.randomUUID(),
      name: name.trim(),
      saved: new Date().toISOString(),
      session,
      rules,
      referenceCount: eligible,
      signals: passed,
      coverage: data.status,
    };
    try {
      saveVersion(version);
      setSaved(version.id);
      setFeedback(
        eligible
          ? 'Saved this version with its rules and research window.'
          : 'Saved the rules with zero eligible examples in this research window.',
      );
    } catch {
      setFeedback('Browser storage is unavailable. The version could not be saved.');
    }
  }
  return (
    <>
      <div className="research-strip">
        <div>
          <strong>
            {session.symbol} <span>· {session.interval} candles</span>
          </strong>
          <small>
            {dateLabel(session.date)} · {session.time} ET · {data.bars.length} candles in the
            research window
          </small>
        </div>
        <Link prefetch={false} className="textlink" href={walkthrough}>
          Try the SPY dip-bounce example <ArrowRight />
        </Link>
      </div>
      {renderChart(trades, previews)}
      <div className="phasegrid">
        <section className="card phaseform">
          <div className="cardhead">
            <h2>Define the trade</h2>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
          >
            <label htmlFor="setup">Trading idea</label>
            <select
              id="setup"
              value={rules.trigger}
              onChange={(e) => {
                const template = versions.find((v) => 'saved-' + v.id === e.target.value);
                if (template) {
                  change(template.rules);
                  setName(template.name);
                  return;
                }
                const trigger = e.target.value as Rules['trigger'];
                if (trigger === 'custom') setName('My trading idea');
                else if (name === setups[rules.trigger].name || name === 'My trading idea')
                  setName(setups[trigger].name);
                change({ ...rules, trigger, conditions: rules.conditions ?? [defaultCondition] });
              }}
            >
              {Object.entries(setups).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.name}
                </option>
              ))}
              {versions.some((v) => v.rules.trigger === 'custom') && (
                <optgroup label="My saved ideas">
                  {versions
                    .filter((v) => v.rules.trigger === 'custom')
                    .map((v) => (
                      <option value={'saved-' + v.id} key={v.id}>
                        {v.name}
                      </option>
                    ))}
                </optgroup>
              )}
            </select>
            <p className="rule-question">{setups[rules.trigger].question}</p>
            {rules.trigger === 'custom' && <Conditions rules={rules} change={change} />}
            <label className="check">
              <input
                type="checkbox"
                checked={rules.higherVolume}
                onChange={(e) => change({ ...rules, higherVolume: e.target.checked })}
              />
              Require higher volume than the previous candle
            </label>
            <Execution rules={rules} change={change} />
            <label htmlFor="name">Strategy name</label>
            <input
              id="name"
              value={name}
              maxLength={80}
              required
              onChange={(e) => {
                setName(e.target.value);
                setSaved('');
                setFeedback('');
              }}
            />
            <div className="save-actions">
              <button
                className="primary"
                disabled={!name.trim() || !valid || isCalendar(session.interval)}
              >
                Save version
              </button>
              {savedVersion && validationEnabled && (
                <Link className="button" prefetch={false} href={validationLink(savedVersion)}>
                  Test this version <ArrowRight />
                </Link>
              )}
            </div>
            {feedback && (
              <p className="helper" role="status">
                {feedback}
              </p>
            )}
          </form>
        </section>
        <section className="card">
          <div className="cardhead">
            <h2>Check the historical examples</h2>
          </div>
          <div className="phasebody">
            {examples.length ? (
              <>
                <strong className="preview-lead">
                  {passed} {passed === 1 ? 'signal' : 'signals'} in {eligible} eligible candles
                </strong>
                <p className="helper">
                  A pass means the buy rule fired. Inspect a time below to see the evidence and the
                  simulated exit.
                </p>
                <Preview examples={examples} session={session} />
              </>
            ) : (
              <p className="notice">
                {data.error ||
                  (isCalendar(session.interval)
                    ? 'Choose an intraday interval in the workbench, or open the SPY example above.'
                    : !valid
                      ? 'Check the holding period (1–30 bars) and enabled exit percentages (0.01–20%).'
                      : 'This window has no candles to evaluate. Choose another date or the SPY example.')}
              </p>
            )}
            <p className="helper">Data coverage · {data.status.toLowerCase()}</p>
            {data.warnings.map((w) => (
              <p className="notice" key={w}>
                {w}
              </p>
            ))}
            <Link prefetch={false} className="textlink" href={'/?' + sessionQuery(session)}>
              Inspect these candles on the chart <ArrowRight />
            </Link>
          </div>
        </section>
      </div>
      <section className="card library">
        <div className="cardhead">
          <h2>
            Saved strategies <span className="count">{versions.length}</span>
          </h2>
        </div>
        <div className="phasebody">
          {!versions.length && (
            <p className="helper">
              Save a version above to keep its exact settings in this browser and test them on later
              dates.
            </p>
          )}
          {versions.map((v) => (
            <div key={v.id} className="libraryrow">
              <div>
                <strong>{v.name}</strong>
                <small>
                  {v.session.symbol} · {dateLabel(v.session.date)} · {v.session.time} ET ·{' '}
                  {v.session.interval} · {v.referenceCount} eligible candles
                </small>
              </div>
              <div className="save-actions">
                <button
                  className="button"
                  onClick={() => {
                    change(v.rules);
                    setName(v.name);
                    setFeedback('Copied saved rules into the current research window.');
                  }}
                >
                  Copy rules
                </button>
                {validationEnabled && (
                  <Link prefetch={false} className="button" href={validationLink(v)}>
                    Test version <ArrowRight />
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
