import { price, seconds, type Bar, type Interval, type Session } from '../market.ts';

export const setups = {
  breakout: {
    name: 'Price breakout',
    question: 'Does strength continue after a close above the previous high?',
  },
  bounce: {
    name: 'Dip and recovery',
    question:
      'After a falling candle, does price make a lower low and recover above the previous close?',
  },
  pullback: {
    name: 'Buy a pullback',
    question: 'Does price rebound after a close below the previous low?',
  },
  momentum: { name: 'Rising close', question: 'Does a higher close carry into the next bars?' },
  engulfing: {
    name: 'Bullish engulfing',
    question: 'Does buying continue when an up candle covers the body of the previous down candle?',
  },
  inside: {
    name: 'Inside bar',
    question: 'What happens after the whole candle stays within the previous high and low?',
  },
  custom: {
    name: 'Create a custom idea',
    question: 'Build a signal from the current and previous candle. Every condition must pass.',
  },
} as const;
export const fields = ['open', 'high', 'low', 'close'] as const;
export type Condition = {
  field: (typeof fields)[number];
  operator: 'above' | 'below';
  previous: (typeof fields)[number];
};
export const defaultCondition: Condition = { field: 'close', operator: 'above', previous: 'open' };
export const entryModes = {
  open: 'Next candle open',
  confirmation: 'After a confirming up candle',
} as const;
export type Rules = {
  trigger: keyof typeof setups;
  higherVolume: boolean;
  stopPct: number;
  targetPct: number;
  conditions?: Condition[];
  entry?: keyof typeof entryModes;
  holdBars?: number;
  useStop?: boolean;
  useTarget?: boolean;
};
export type Version = {
  id: string;
  name: string;
  saved: string;
  session: Session;
  rules: Rules;
  referenceCount: number;
  coverage: string;
  signals?: number;
};
export type Trade = {
  barTime: number;
  entry: number;
  exit: number;
  exitTime?: number;
  exitReason: 'Stop loss' | 'Profit target' | 'Bar close';
  gross: number;
};
export type Example = {
  t: number;
  state: 'Passed' | 'Failed' | 'Insufficient data';
  reason: string;
  cause?: 'history' | 'price' | 'volume' | 'confirmation' | 'match';
  net?: number;
  baseline?: number;
  trade?: Trade;
};
export const initialRules: Rules = {
  trigger: 'breakout',
  higherVolume: false,
  stopPct: 0.5,
  targetPct: 1,
};
export const walkthrough =
  '/strategy?symbol=SPY&date=2024-04-01&time=09%3A30&interval=5m&idea=bounce';
export function validRules(r: Rules) {
  return (
    !!r &&
    Object.hasOwn(setups, r.trigger) &&
    typeof r.higherVolume === 'boolean' &&
    [r.stopPct, r.targetPct].every((n) => Number.isFinite(n) && n >= 0.01 && n <= 20) &&
    (r.entry === undefined || Object.hasOwn(entryModes, r.entry)) &&
    (r.holdBars === undefined ||
      (Number.isInteger(r.holdBars) && r.holdBars >= 1 && r.holdBars <= 30)) &&
    [r.useStop, r.useTarget].every((v) => v === undefined || typeof v === 'boolean') &&
    (r.trigger !== 'custom' ||
      (Array.isArray(r.conditions) &&
        r.conditions.length > 0 &&
        r.conditions.length <= 6 &&
        r.conditions.every(
          (c) =>
            c &&
            fields.includes(c.field) &&
            fields.includes(c.previous) &&
            ['above', 'below'].includes(c.operator),
        )))
  );
}
export function describeRules(r: Rules) {
  const signal =
    r.trigger === 'custom'
      ? r
          .conditions!.map(
            (c) => 'current ' + c.field + ' ' + c.operator + ' previous ' + c.previous,
          )
          .join(' and ')
      : setups[r.trigger].name;
  return [
    signal,
    r.higherVolume ? 'higher volume required' : '',
    entryModes[r.entry ?? 'open'],
    r.useStop !== false ? 'stop ' + r.stopPct + '%' : '',
    r.useTarget !== false ? 'target ' + r.targetPct + '%' : '',
    'exit by bar ' + (r.holdBars ?? 1) + ' close',
  ]
    .filter(Boolean)
    .join(' · ');
}
function checkPrice(prev: Bar, current: Bar, rules: Rules) {
  const trigger = rules.trigger;
  if (trigger === 'custom') {
    const checks = rules.conditions!.map((c) => {
      const a = current[c.field],
        b = prev[c.previous];
      return {
        passed: c.operator === 'above' ? a > b : a < b,
        reason:
          'Current ' +
          c.field +
          ' ' +
          price(a) +
          ' must be ' +
          c.operator +
          ' previous ' +
          c.previous +
          ' ' +
          price(b) +
          '.',
      };
    });
    return {
      passed: checks.every((c) => c.passed),
      reason: checks.map((c) => c.reason + ' ' + (c.passed ? 'Passed.' : 'Failed.')).join(' '),
    };
  }
  if (trigger === 'momentum')
    return {
      passed: current.close > prev.close,
      reason:
        'Current close ' +
        price(current.close) +
        ' must exceed the previous close of ' +
        price(prev.close) +
        '.',
    };
  if (trigger === 'inside')
    return {
      passed: current.high <= prev.high && current.low >= prev.low,
      reason:
        'Current range ' +
        price(current.low) +
        '–' +
        price(current.high) +
        ' must fit inside ' +
        price(prev.low) +
        '–' +
        price(prev.high) +
        '.',
    };
  if (trigger === 'engulfing')
    return {
      passed:
        prev.close < prev.open &&
        current.close > current.open &&
        current.open <= prev.close &&
        current.close >= prev.open,
      reason:
        'An up candle must cover the down candle’s body. Previous open/close ' +
        price(prev.open) +
        ' / ' +
        price(prev.close) +
        ', current ' +
        price(current.open) +
        ' / ' +
        price(current.close) +
        '.',
    };
  if (trigger === 'bounce') {
    if (prev.close >= prev.open)
      return { passed: false, reason: 'The previous candle did not close below its open.' };
    if (current.low >= prev.low)
      return {
        passed: false,
        reason:
          'The low ' +
          price(current.low) +
          ' did not break the previous low ' +
          price(prev.low) +
          '.',
      };
    const passed = current.close > prev.close;
    return {
      passed,
      reason:
        'Price dipped to ' +
        price(current.low) +
        '. The close of ' +
        price(current.close) +
        (passed ? ' recovered above ' : ' did not recover above ') +
        price(prev.close) +
        '.',
    };
  }
  const up = trigger === 'breakout',
    level = up ? prev.high : prev.low;
  const passed = up ? current.close > level : current.close < level;
  const comparison =
    current.close === level ? 'equal to' : current.close > level ? 'above' : 'below';
  return {
    passed,
    reason:
      'The close of ' +
      price(current.close) +
      ' was ' +
      comparison +
      ' the previous ' +
      (up ? 'high' : 'low') +
      ' of ' +
      price(level) +
      '.',
  };
}
export function ruleExitLevels(entry: number, rules: Rules) {
  return {
    stop: rules.useStop !== false ? entry * (1 - rules.stopPct / 100) : undefined,
    target: rules.useTarget !== false ? entry * (1 + rules.targetPct / 100) : undefined,
  };
}

export function evaluate(bars: Bar[], interval: Interval, rules: Rules, costBps = 0): Example[] {
  const step = seconds[interval] * 1000;
  const holding = rules.holdBars ?? 1;
  const confirmation = rules.entry === 'confirmation';
  return bars.map((current, i) => {
    const prev = bars[i - 1],
      entryIndex = i + (confirmation ? 2 : 1),
      endIndex = entryIndex + holding - 1;
    if (!prev || endIndex >= bars.length)
      return {
        t: current.t,
        state: 'Insufficient data',
        cause: 'history',
        reason: !prev
          ? 'The previous candle is outside this window.'
          : 'The window ends before the entry and holding period can be observed.',
      };
    const next = bars[entryIndex];
    for (let j = i - 1; j <= endIndex; j++) {
      if (bars[j].partial || (j > i - 1 && bars[j].t - bars[j - 1].t !== step) || next.open <= 0)
        return {
          t: current.t,
          state: 'Insufficient data',
          cause: 'history',
          reason:
            'A partial candle, missing interval or unavailable entry price interrupts this example.',
        };
    }
    const signal = checkPrice(prev, current, rules);
    const volumePass = !rules.higherVolume || current.volume > prev.volume;
    const confirmed = !confirmation || bars[i + 1].close > bars[i + 1].open;
    const cause = !signal.passed
      ? 'price'
      : !volumePass
        ? 'volume'
        : !confirmed
          ? 'confirmation'
          : 'match';
    const passed = cause === 'match';
    const { stop, target } = ruleExitLevels(next.open, rules);
    let exitReason: Trade['exitReason'] = 'Bar close',
      exit = bars[endIndex].close,
      exitTime = bars[endIndex].t;
    for (let j = entryIndex; j <= endIndex; j++) {
      const b = bars[j];
      // An opening gap fills first. With unknown intrabar order, use the stop first.
      const openStop = stop !== undefined && b.open <= stop;
      const openTarget = target !== undefined && b.open >= target;
      if (
        openStop ||
        openTarget ||
        (stop !== undefined && b.low <= stop) ||
        (target !== undefined && b.high >= target)
      ) {
        const stopped = openStop || (!openTarget && stop !== undefined && b.low <= stop);
        exitReason = stopped ? 'Stop loss' : 'Profit target';
        const level = stopped ? stop : target;
        if (level !== undefined) exit = openStop || openTarget ? b.open : level;
        exitTime = b.t;
        break;
      }
    }
    const gross = 100 * (exit / next.open - 1),
      net = gross - costBps / 100;
    const reason =
      signal.reason +
      (rules.higherVolume
        ? ' Volume ' +
          current.volume.toLocaleString('en-US') +
          (volumePass ? ' exceeded ' : ' did not exceed ') +
          prev.volume.toLocaleString('en-US') +
          '.'
        : '') +
      (confirmation
        ? confirmed
          ? ' The following candle confirmed the entry.'
          : ' The following candle did not close above its open.'
        : '');
    return {
      t: current.t,
      state: passed ? 'Passed' : 'Failed',
      cause,
      reason,
      baseline: net,
      net: passed ? net : undefined,
      trade: passed
        ? { barTime: next.t, entry: next.open, exit, exitTime, exitReason, gross }
        : undefined,
    };
  });
}
