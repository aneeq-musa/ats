// The calculation library available to formulas. To add a capability, add one entry here;
// indicators that use it are then plain rows in the catalog.
import { isCalendar } from '../market.ts';
import {
  anchoredVwapStats, barsSince, candleSource, change, dmi, highestBars, isEventAnchor, lowestBars,
  macd, meanDeviation, movingAverage, pivots, rolling, rsi, sma, smooth, stdev, sum,
  supertrend, trueRange, valueWhen, vwap, vwma, wma, eventAnchors, type Series,
} from './studies.ts';
import {
  colorValue, isColors, truth, transparency,
  type Arguments, type Context, type PineFunction, type Value,
} from './pine-runtime.ts';

/** `ta.name(source, length)` calculations. `windowed` ones cost length × candles. */
function overWindow(
  calculate: (v: Series, n: number, context: Context) => Series,
  options: { windowed?: boolean; source?: string; length?: number } = {},
): PineFunction {
  return {
    keys: ['source', 'length'],
    positional: options.source ? (count) => (count === 1 ? ['length'] : undefined) : undefined,
    run(get, context) {
      const source = get('source', options.source ? context.variable(options.source) : undefined);
      const n = context.length(get('length', options.length));
      if (options.windowed) context.charge(n * context.bars.length);
      return calculate(context.series(source), n, context);
    },
  };
}

const extreme = (pick: (w: Series) => number, source: string) =>
  overWindow((v, n) => rolling(v, n, pick), { windowed: true, source });
const extremeBars = (calculate: (v: Series, n: number) => Series, source: string) =>
  overWindow(calculate, { windowed: true, source });

function pivotFunction(high: boolean): PineFunction {
  return {
    keys: ['source', 'leftbars', 'rightbars'],
    positional: (count) => (count === 2 ? ['leftbars', 'rightbars'] : undefined),
    run(get, context) {
      const source = context.series(get('source', context.variable(high ? 'high' : 'low')));
      const left = context.length(get('leftbars'), 0), right = context.length(get('rightbars'), 0);
      context.charge((left + right) * context.bars.length);
      return pivots(source, left, right, high);
    },
  };
}

function cross(above: boolean, below: boolean): PineFunction {
  return {
    keys: ['source1', 'source2'],
    run(get, context) {
      const a = context.series(get('source1')), b = context.series(get('source2'));
      return a.map((v, i) => +(
        (above && v > b[i] && a[i - 1] <= b[i - 1]) || (below && v < b[i] && a[i - 1] >= b[i - 1])
      ));
    },
  };
}

const unary = (key: string, operation: (v: number) => number): PineFunction => ({
  keys: [key],
  run: (get, context) => context.pair(get(key), 0, operation),
});

function variadic(operation: (...values: number[]) => number): PineFunction {
  const keys = Array.from({ length: 8 }, (_, i) => `number${i}`);
  return {
    keys,
    run(get, context) {
      let result = context.pair(get('number0'), get('number1'), operation);
      for (let i = 2; i < keys.length; i++) {
        const next = get(keys[i], 'end');
        if (next === 'end') break;
        result = context.pair(result, next, operation);
      }
      return result;
    },
  };
}

const input: PineFunction = {
  keys: ['defval', 'title'],
  named: ['minval', 'maxval', 'step', 'tooltip', 'group', 'inline', 'confirm', 'display'],
  run: (get) => get('defval'),
};

export const pineFunctions: Record<string, PineFunction> = {
  input,
  'input.float': input,
  'input.bool': input,
  'input.source': input,
  'input.string': input,
  'input.color': input,
  'input.int': {
    ...input,
    run(get) {
      const value = get('defval');
      if (typeof value !== 'number' || !Number.isInteger(value))
        throw new Error('input.int requires an integer default.');
      return value;
    },
  },

  'ta.sma': overWindow(sma, { windowed: true }),
  'ta.ema': overWindow((v, n) => smooth(v, n)),
  'ta.rma': overWindow((v, n) => smooth(v, n, true)),
  'ta.wma': overWindow(wma, { windowed: true }),
  'ta.vwma': overWindow((v, n, c) => vwma(v, c.series(c.variable('volume')!), n), { windowed: true }),
  'ta.rsi': overWindow(rsi),
  'ta.stdev': overWindow(stdev, { windowed: true }),
  'ta.dev': overWindow(meanDeviation, { windowed: true }),
  'ta.change': overWindow(change, { length: 1 }),
  'ta.roc': overWindow((v, n) => v.map((x, i) => (100 * (x - (v[i - n] ?? NaN))) / v[i - n])),
  'ta.highest': extreme((w) => Math.max(...w), 'high'),
  'ta.lowest': extreme((w) => Math.min(...w), 'low'),
  'ta.highestbars': extremeBars(highestBars, 'high'),
  'ta.lowestbars': extremeBars(lowestBars, 'low'),
  'math.sum': overWindow((v, n) => rolling(v, n, sum), { windowed: true }),

  'ta.atr': {
    keys: ['length'],
    run: (get, c) => smooth(trueRange(c.bars), c.length(get('length')), true),
  },
  'ta.tr': { keys: ['handle_na'], run: (get, c) => trueRange(c.bars, truth(c.number(get('handle_na', 0), 'handle_na'))) },
  'ta.vwap': {
    keys: ['source'],
    run: (get, c) => vwap(c.bars, c.interval, c.series(get('source', c.variable('hlc3')))),
  },
  'ta.macd': {
    keys: ['source', 'fastlen', 'slowlen', 'siglen'],
    run: (get, c) => macd(
      c.series(get('source')), c.length(get('fastlen')), c.length(get('slowlen')), c.length(get('siglen')),
    ),
  },
  'ta.bb': {
    keys: ['series', 'length', 'mult'],
    run(get, c) {
      const v = c.series(get('series')), n = c.length(get('length'));
      const mult = c.number(get('mult'), 'Multiplier');
      c.charge(2 * n * c.bars.length);
      const mid = sma(v, n), dev = stdev(v, n);
      return [mid, mid.map((x, i) => x + mult * dev[i]), mid.map((x, i) => x - mult * dev[i])];
    },
  },
  'ta.stoch': {
    keys: ['source', 'high', 'low', 'length'],
    named: ['peak', 'valley', 'period'],
    run(get, c) {
      const n = c.length(get('length', get('period', 'missing')));
      const source = c.series(get('source'));
      c.charge(2 * n * c.bars.length);
      const top = rolling(c.series(get('high', get('peak', 'missing'))), n, (w) => Math.max(...w));
      const bottom = rolling(c.series(get('low', get('valley', 'missing'))), n, (w) => Math.min(...w));
      return source.map((v, i) => (top[i] > bottom[i] ? (100 * (v - bottom[i])) / (top[i] - bottom[i]) : NaN));
    },
  },
  'ta.dmi': {
    keys: ['diLength', 'adxSmoothing'],
    run: (get, c) => dmi(c.bars, c.length(get('diLength')), c.length(get('adxSmoothing'))),
  },
  'ta.supertrend': {
    keys: ['factor', 'atrPeriod'],
    run: (get, c) => supertrend(c.bars, c.number(get('factor'), 'Factor', 0), c.length(get('atrPeriod'))),
  },
  'ta.pivothigh': pivotFunction(true),
  'ta.pivotlow': pivotFunction(false),
  'ta.barssince': { keys: ['condition'], run: (get, c) => barsSince(c.flags(get('condition'))) },
  'ta.valuewhen': {
    keys: ['condition', 'source', 'occurrence'],
    run: (get, c) => valueWhen(c.flags(get('condition')), c.series(get('source')), c.length(get('occurrence'), 0)),
  },
  'ta.cum': {
    keys: ['source'],
    run(get, c) {
      let total = 0;
      return c.series(get('source')).map((v) => (Number.isFinite(v) ? (total += v) : NaN));
    },
  },
  'ta.cross': cross(true, true),
  'ta.crossover': cross(true, false),
  'ta.crossunder': cross(false, true),

  na: unary('x', (v) => +Number.isNaN(v)),
  nz: {
    keys: ['source', 'replacement'],
    run: (get, c) => c.pair(get('source'), get('replacement', 0), (v, r) => (Number.isNaN(v) ? r : v)),
  },
  fixnan: {
    keys: ['source'],
    run(get, c) {
      let held = NaN;
      return c.series(get('source')).map((v) => (Number.isFinite(v) ? (held = v) : held));
    },
  },
  'math.abs': unary('number', Math.abs),
  'math.round': unary('number', Math.round),
  'math.sign': unary('number', Math.sign),
  'math.max': variadic(Math.max),
  'math.min': variadic(Math.min),
  'math.avg': variadic((a, b) => (a + b) / 2),
  'str.tostring': {
    keys: ['value'],
    run: (get, c) => String(Number(c.number(get('value'), 'str.tostring value').toFixed(8))),
  },
  'color.new': {
    keys: ['color', 'transp'],
    run(get, c) {
      const source = get('color');
      const amount = c.number(get('transp'), 'Transparency', 0, 100);
      if (isColors(source)) return { colors: source.colors.map((color) => transparency(color, amount)) };
      return transparency(colorValue(source).color ?? '', amount);
    },
  },
};

function vwapStats(get: Arguments, c: Context): Series[] {
  const anchor = c.string(get('anchor'), 'Anchor');
  const result = anchoredVwapStats(c.bars, c.series(get('source')), anchor, c.events);
  if (isEventAnchor(anchor) && c.bars.length) {
    const noun = eventAnchors[anchor];
    const end = (i: number) => c.bars[i].endT ?? c.bars[i].t;
    const dates: (number | string)[] = c.events?.[noun] ?? [];
    const before = (t: number) => dates.some((date) =>
      typeof date === 'number' ? date <= t : date <= new Date(t).toLocaleDateString('en-CA', { timeZone: 'America/New_York' }));
    if (!c.events) c.warn(`The ${noun} dates are not loaded yet.`);
    else if (!before(end(c.bars.length - 1))) c.warn(`No ${noun} date is on record on or before these candles.`);
    else if (before(end(0))) c.warn(`The ${anchor.toLowerCase()} anchor is older than the loaded candles. Scroll back for a complete VWAP.`);
  }
  return result;
}

/** Terminal extensions, available only to formulas stored in the indicator catalog. */
export const catalogFunctions: Record<string, PineFunction> = {
  'ats.intraday': { keys: [], run: (_, c) => Number(!isCalendar(c.interval)) },
  'ats.source': {
    keys: ['name'],
    run: (get, c) => candleSource(c.bars, c.string(get('name'), 'Source')),
  },
  'ats.ma': {
    keys: ['source', 'length', 'type'],
    run(get, c) {
      const values = c.series(get('source'));
      const n = c.length(get('length'));
      c.charge(n * c.bars.length);
      return movingAverage(values, c.series(c.variable('volume')!), n, c.string(get('type'), 'Moving average type'));
    },
  },
  'ats.true_range': { keys: [], run: (_, c) => trueRange(c.bars) },
  'ats.vwap': { keys: ['source', 'anchor'], run: (get, c): Value => vwapStats(get, c)[0] },
  'ats.vwap_stats': { keys: ['source', 'anchor'], run: vwapStats },
  'ats.extremes': {
    keys: ['high', 'low', 'length'],
    run(get, c) {
      const high = c.series(get('high')), low = c.series(get('low'));
      const n = c.length(get('length', 0), 0);
      const start = n ? Math.max(0, high.length - n) : 0;
      let top = -Infinity, bottom = Infinity, topAt = NaN, bottomAt = NaN;
      for (let i = start; i < high.length; i++) {
        if (high[i] >= top) { top = high[i]; topAt = i; }
        if (low[i] <= bottom) { bottom = low[i]; bottomAt = i; }
      }
      if (!Number.isFinite(top)) top = NaN;
      if (!Number.isFinite(bottom)) bottom = NaN;
      return [
        ...[top, bottom, topAt, bottomAt].map((value) => high.map(() => value)),
        high.map((_, i) => +(i >= start)),
      ];
    },
  },
};
