import { X } from 'lucide-react';
import {
  defaultCondition,
  entryModes,
  fields,
  type Rules,
  type Condition,
} from '@/lib/research/rules';

type Props = { rules: Rules; change: (r: Rules) => void };
export function Conditions({ rules, change }: Props) {
  const conditions = rules.conditions ?? [defaultCondition];
  function edit(index: number, patch: Partial<Condition>) {
    change({
      ...rules,
      conditions: conditions.map((c, i) => (i === index ? { ...c, ...patch } : c)),
    });
  }
  return (
    <fieldset className="rule-editor">
      <legend>Entry conditions</legend>
      {conditions.map((c, i) => (
        <div className="condition-row" key={i}>
          <label>
            Current candle
            <select
              value={c.field}
              onChange={(e) => edit(i, { field: e.target.value as Condition['field'] })}
            >
              {fields.map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
          </label>
          <label>
            Comparison
            <select
              value={c.operator}
              onChange={(e) => edit(i, { operator: e.target.value as Condition['operator'] })}
            >
              <option>above</option>
              <option>below</option>
            </select>
          </label>
          <label>
            Previous candle
            <select
              value={c.previous}
              onChange={(e) => edit(i, { previous: e.target.value as Condition['previous'] })}
            >
              {fields.map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
          </label>
          {conditions.length > 1 && (
            <button
              type="button"
              className="iconicon"
              aria-label={'Remove condition ' + (i + 1)}
              onClick={() => change({ ...rules, conditions: conditions.filter((_, k) => k !== i) })}
            >
              <X />
            </button>
          )}
        </div>
      ))}
      <button
        className="button"
        type="button"
        disabled={conditions.length >= 6}
        onClick={() => change({ ...rules, conditions: [...conditions, { ...defaultCondition }] })}
      >
        Add condition
      </button>
    </fieldset>
  );
}
export function Execution({ rules, change }: Props) {
  return (
    <>
      <h3 className="form-section">Entry and exit</h3>
      <div className="formpair">
        <label>
          Buy at
          <select
            value={rules.entry ?? 'open'}
            onChange={(e) => change({ ...rules, entry: e.target.value as Rules['entry'] })}
          >
            {Object.entries(entryModes).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Maximum holding period (bars)
          <input
            type="number"
            min="1"
            max="30"
            required
            value={rules.holdBars ?? 1}
            onChange={(e) =>
              change({ ...rules, holdBars: e.target.value ? e.target.valueAsNumber : 0 })
            }
          />
        </label>
      </div>
      <p className="helper">
        {rules.entry === 'confirmation'
          ? 'The candle after the signal must close above its open. Buy at the following open.'
          : 'Buy at the opening price of the candle after a signal.'}{' '}
        Sell at the final holding bar’s close if an enabled exit hasn’t fired.
      </p>
      <div className="formpair">
        {(['stopPct', 'targetPct'] as const).map((k) => {
          const flag = k === 'stopPct' ? 'useStop' : 'useTarget',
            label = k === 'stopPct' ? 'Stop loss' : 'Profit target';
          return (
            <div key={k}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={rules[flag] !== false}
                  onChange={(e) =>
                    change({
                      ...rules,
                      [flag]: e.target.checked,
                      ...(!Number.isFinite(rules[k]) ? { [k]: 1 } : {}),
                    })
                  }
                />
                {label}
              </label>
              {rules[flag] !== false && (
                <label>
                  {label} (%)
                  <input
                    type="number"
                    required
                    min=".01"
                    max="20"
                    step=".01"
                    value={Number.isFinite(rules[k]) ? rules[k] : ''}
                    onChange={(e) => change({ ...rules, [k]: e.target.valueAsNumber })}
                  />
                </label>
              )}
            </div>
          );
        })}
      </div>
      <p className="helper">
        Opening gaps fill at the opening price. If both exits are touched within a candle, the stop
        takes precedence.
      </p>
    </>
  );
}
