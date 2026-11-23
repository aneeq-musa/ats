import { isCalendar, seconds, type Bar, type Interval } from '../market.ts';
import { parseExpression, statements, type Expression } from './pine-parser.ts';
import { simulate, type Backtest, type Order } from './pine-backtest.ts';
import {
  change,
  macd,
  rolling,
  rsi,
  sma,
  smooth,
  stdev,
  sum,
  trueRange,
  vwap,
  vwma,
  type Layer,
  type Series,
} from './studies.ts';

export const pineExample = `//@version=6
strategy("EMA crossover", overlay=true)

fast = ta.ema(close, input.int(9, "Fast length"))
slow = ta.ema(close, input.int(21, "Slow length"))

if ta.crossover(fast, slow)
    strategy.entry("Long", strategy.long)
if ta.crossunder(fast, slow)
    strategy.close("Long")

plot(fast, "Fast EMA", color=color.red)
plot(slow, "Slow EMA", color=color.orange)`;

type Value = number | string | Series | Series[];
type Call = Extract<Expression, { kind: 'call' }>;
type Result = { title: string; layer: Layer; report?: Backtest };
const colors = new Map(
  Object.entries({
    blue: '#345dd5',
    red: '#bd403f',
    green: '#087d70',
    orange: '#a35317',
    purple: '#7549bc',
    aqua: '#138194',
    teal: '#167875',
    yellow: '#8b6c0d',
    black: '#192331',
    white: '#ffffff',
    gray: '#637083',
    silver: '#7d8998',
    lime: '#497c1d',
    fuchsia: '#a344a3',
    maroon: '#8c3d4a',
    navy: '#294568',
    olive: '#717323',
  }),
);
const palette = [...colors.values()].slice(0, 6);
const numericOps: Record<string, (a: number, b: number) => number> = {
  '+': (a, b) => a + b,
  '-': (a, b) => a - b,
  '*': (a, b) => a * b,
  '/': (a, b) => a / b,
  '%': (a, b) => a % b,
  '<': (a, b) => +(a < b),
  '>': (a, b) => +(a > b),
  '<=': (a, b) => +(a <= b),
  '>=': (a, b) => +(a >= b),
  '==': (a, b) => +(a === b),
  '!=': (a, b) => +(a !== b),
  and: (a, b) => +(truth(a) && truth(b)),
  or: (a, b) => +(truth(a) || truth(b)),
};
const truth = (v: number) => Number.isFinite(v) && v !== 0;
const isSeries = (v: Value): v is Series => Array.isArray(v) && typeof v[0] !== 'object';
const isTuple = (v: Value): v is Series[] => Array.isArray(v) && Array.isArray(v[0]);

export function runPine(source: string, bars: Bar[], interval: Interval): Result {
  const program = statements(source);
  if (!program.length) throw new Error('Paste a Pine indicator or strategy to begin.');
  const env = new Map<string, Value>([
    ...(['open', 'high', 'low', 'close', 'volume'] as const).map((key): [string, Series] => [
      key,
      bars.map((b) => b[key]),
    ]),
    ['hl2', bars.map((b) => (b.high + b.low) / 2)],
    ['hlc3', bars.map((b) => (b.high + b.low + b.close) / 3)],
    ['ohlc4', bars.map((b) => (b.open + b.high + b.low + b.close) / 4)],
    ['bar_index', bars.map((_, i) => i)],
    ['true', 1],
    ['false', 0],
    ['na', NaN],
  ]);
  const layer: Layer = { id: 'pine', label: '', overlay: false, traces: [] };
  const orders: Order[] = [];
  let strategy = false,
    onClose = false,
    declared = false,
    work = 0;
  const limit = 35000000;

  function charge(cost: number) {
    work += cost;
    if (work > limit) throw new Error('Script exceeds the calculation limit for this window.');
  }
  function asNumber(v: Value, name: string, min = -Infinity, max = Infinity) {
    if (typeof v !== 'number' || !Number.isFinite(v) || v < min || v > max)
      throw new Error(
        `${name} must be a number${Number.isFinite(max) ? ` from ${min} to ${max}` : ''}.`,
      );
    return v;
  }
  function asString(v: Value, name: string) {
    if (typeof v !== 'string') throw new Error(`${name} must be text.`);
    return v;
  }
  function length(v: Value, min = 1) {
    const n = asNumber(v, 'Length or lookback', min, 1000);
    if (!Number.isInteger(n)) throw new Error('Length or lookback must be an integer.');
    return n;
  }
  function series(v: Value): Series {
    if (isSeries(v)) return v;
    if (typeof v !== 'number') throw new Error('Expected a numeric or boolean series.');
    charge(bars.length);
    return bars.map(() => v);
  }
  function pair(a: Value, b: Value, operation: (a: number, b: number) => number): Value {
    if (typeof a === 'number' && typeof b === 'number') return operation(a, b);
    const x = series(a),
      y = series(b);
    return x.map((v, i) => operation(v, y[i]));
  }
  function argumentsFor(call: Call, keys: string[], aliases: string[] = []) {
    const args = new Map<string, Value>();
    let i = 0,
      named = false;
    for (const arg of call.args) {
      if (arg.key) named = true;
      else if (named) throw new Error('Use positional arguments before named arguments.');
      const key = arg.key ?? keys[i++];
      if (!key || (!keys.includes(key) && !aliases.includes(key)))
        throw new Error(`Unsupported argument "${key ?? i}" for ${call.name}.`);
      if (args.has(key)) throw new Error(`Duplicate argument "${key}".`);
      args.set(key, evaluate(arg.expression));
    }
    return (key: string, fallback?: Value) => {
      const value = args.get(key) ?? fallback;
      if (value === undefined) throw new Error(`${call.name} requires "${key}".`);
      return value;
    };
  }
  function evaluate(node: Expression): Value {
    charge(bars.length);
    switch (node.kind) {
      case 'number':
      case 'string':
        return node.value;
      case 'name': {
        if (env.has(node.value)) return env.get(node.value)!;
        if (node.value.startsWith('color.') && colors.has(node.value.slice(6)))
          return colors.get(node.value.slice(6))!;
        if (/^#[\da-f]{6}(?:[\da-f]{2})?$/i.test(node.value)) return node.value;
        if (
          [
            'strategy.long',
            'strategy.short',
            'plot.style_line',
            'plot.style_linebr',
            'plot.style_histogram',
            'plot.style_columns',
            'plot.style_circles',
          ].includes(node.value)
        )
          return node.value;
        throw new Error(`Unknown or unsupported name "${node.value}".`);
      }
      case 'history': {
        const values = series(evaluate(node.value)),
          n = length(evaluate(node.offset), 0);
        return values.map((_, i) => values[i - n] ?? NaN);
      }
      case 'unary': {
        const value = evaluate(node.value);
        return pair(value, 0, (v) =>
          node.operator === 'not' ? +!truth(v) : node.operator === '-' ? -v : v,
        );
      }
      case 'binary': {
        const left = evaluate(node.left),
          right = evaluate(node.right),
          op = node.operator;
        if (
          typeof left === 'string' &&
          typeof right === 'string' &&
          ['==', '!=', '+'].includes(op)
        )
          return op === '+' ? left + right : +(op === '==' ? left === right : left !== right);
        const operation = numericOps[op];
        return pair(
          left,
          right,
          ['<', '>', '<=', '>=', '==', '!='].includes(op)
            ? (a, b) => (Number.isFinite(a) && Number.isFinite(b) ? operation(a, b) : 0)
            : operation,
        );
      }
      case 'choose': {
        const condition = evaluate(node.condition),
          yes = evaluate(node.yes),
          no = evaluate(node.no);
        if (typeof condition === 'number') return truth(condition) ? yes : no;
        const a = series(yes),
          b = series(no);
        return series(condition).map((v, i) => (truth(v) ? a[i] : b[i]));
      }
      case 'call':
        return functionValue(node);
    }
  }
  function functionValue(call: Call): Value {
    const name = call.name;
    if (
      [
        'input',
        'input.int',
        'input.float',
        'input.bool',
        'input.source',
        'input.string',
      ].includes(name)
    ) {
      const get = argumentsFor(
        call,
        ['defval', 'title'],
        ['minval', 'maxval', 'step', 'tooltip', 'group', 'inline', 'confirm', 'display'],
      );
      const value = get('defval');
      if (name === 'input.int' && (typeof value !== 'number' || !Number.isInteger(value)))
        throw new Error('input.int requires an integer default.');
      return value;
    }
    if (name === 'ta.atr')
      return smooth(trueRange(bars), length(argumentsFor(call, ['length'])('length')), true);
    if (name === 'ta.vwap')
      return vwap(
        bars,
        interval,
        series(argumentsFor(call, ['source'])('source', env.get('hlc3'))),
      );
    if (name === 'ta.macd') {
      const get = argumentsFor(call, ['source', 'fastlen', 'slowlen', 'siglen']);
      return macd(
        series(get('source')),
        length(get('fastlen')),
        length(get('slowlen')),
        length(get('siglen')),
      );
    }
    if (name === 'ta.bb') {
      const get = argumentsFor(call, ['series', 'length', 'mult']);
      const v = series(get('series')),
        n = length(get('length')),
        mult = asNumber(get('mult'), 'Multiplier');
      charge(2 * n * bars.length);
      const mid = sma(v, n),
        dev = stdev(v, n);
      return [mid, mid.map((x, i) => x + mult * dev[i]), mid.map((x, i) => x - mult * dev[i])];
    }
    if (name === 'ta.stoch') {
      const get = argumentsFor(call, ['source', 'peak', 'valley', 'period']);
      const n = length(get('period')),
        src = series(get('source'));
      charge(2 * n * bars.length);
      const hi = rolling(series(get('peak')), n, (v) => Math.max(...v));
      const lo = rolling(series(get('valley')), n, (v) => Math.min(...v));
      return src.map((v, i) => (hi[i] > lo[i] ? (100 * (v - lo[i])) / (hi[i] - lo[i]) : NaN));
    }
    if (['ta.cross', 'ta.crossover', 'ta.crossunder'].includes(name)) {
      const get = argumentsFor(call, ['source1', 'source2']);
      const a = series(get('source1')),
        b = series(get('source2'));
      return a.map(
        (v, i) =>
          +(
            (name !== 'ta.crossunder' && v > b[i] && a[i - 1] <= b[i - 1]) ||
            (name !== 'ta.crossover' && v < b[i] && a[i - 1] >= b[i - 1])
          ),
      );
    }
    if (
      [
        'ta.sma',
        'ta.ema',
        'ta.rma',
        'ta.wma',
        'ta.vwma',
        'ta.rsi',
        'ta.stdev',
        'ta.change',
        'ta.roc',
        'ta.highest',
        'ta.lowest',
        'math.sum',
      ].includes(name)
    ) {
      const extreme = name === 'ta.highest' || name === 'ta.lowest';
      const single = extreme && call.args.length === 1;
      const get = argumentsFor(call, single ? ['length'] : ['source', 'length']);
      const v = series(
        single ? env.get(name === 'ta.highest' ? 'high' : 'low')! : get('source'),
      );
      const n = length(get('length', name === 'ta.change' ? 1 : undefined));
      if (
        [
          'ta.sma',
          'ta.wma',
          'ta.vwma',
          'ta.stdev',
          'ta.highest',
          'ta.lowest',
          'math.sum',
        ].includes(name)
      )
        charge(n * bars.length);
      switch (name) {
        case 'ta.sma':
          return sma(v, n);
        case 'ta.ema':
          return smooth(v, n);
        case 'ta.rma':
          return smooth(v, n, true);
        case 'ta.wma':
          return rolling(v, n, (w) => sum(w.map((x, i) => x * (i + 1))) / ((n * (n + 1)) / 2));
        case 'ta.vwma':
          return vwma(v, bars, n);
        case 'ta.rsi':
          return rsi(v, n);
        case 'ta.stdev':
          return stdev(v, n);
        case 'ta.change':
          return change(v, n);
        case 'ta.roc':
          return v.map((x, i) => 100 * (x / v[i - n] - 1));
        case 'ta.highest':
          return rolling(v, n, (w) => Math.max(...w));
        case 'ta.lowest':
          return rolling(v, n, (w) => Math.min(...w));
        case 'math.sum':
          return rolling(v, n, sum);
      }
    }
    if (name === 'na') return pair(argumentsFor(call, ['x'])('x'), 0, (v) => +Number.isNaN(v));
    if (name === 'nz') {
      const get = argumentsFor(call, ['source', 'replacement']);
      return pair(get('source'), get('replacement', 0), (v, replacement) =>
        Number.isNaN(v) ? replacement : v,
      );
    }
    if (name === 'math.abs')
      return pair(argumentsFor(call, ['number'])('number'), 0, Math.abs);
    if (name === 'math.max' || name === 'math.min') {
      const get = argumentsFor(call, ['number0', 'number1']);
      return pair(get('number0'), get('number1'), name === 'math.max' ? Math.max : Math.min);
    }
    if (name === 'color.new') {
      const get = argumentsFor(call, ['color', 'transp']);
      const color = asString(get('color'), 'Color');
      if (!/^#[\da-f]{6}(?:[\da-f]{2})?$/i.test(color))
        throw new Error('Use a Pine color constant or hex color.');
      const alpha = Math.round(
        255 * (1 - asNumber(get('transp'), 'Transparency', 0, 100) / 100),
      );
      return color.slice(0, 7) + alpha.toString(16).padStart(2, '0');
    }
    throw new Error(`Unsupported function "${name}".`);
  }
  function execute(call: Call, condition: Series | undefined) {
    if (call.name === 'indicator' || call.name === 'strategy') {
      if (declared || condition)
        throw new Error('Use one declaration at the start of the script.');
      strategy = call.name === 'strategy';
      const get = argumentsFor(
        call,
        ['title', 'shorttitle', 'overlay'],
        strategy ? ['process_orders_on_close'] : [],
      );
      layer.label = asString(get('title'), 'Script title').trim() || 'Untitled script';
      layer.overlay = !!asNumber(get('overlay', 0), 'Overlay', 0, 1);
      onClose = !!asNumber(get('process_orders_on_close', 0), 'Process orders on close', 0, 1);
      declared = true;
      return;
    }
    if (!declared) throw new Error('Start with indicator() or strategy().');
    if (call.name === 'plot' || call.name === 'hline') {
      if (condition) throw new Error('Put plots outside conditional blocks.');
      if (layer.traces.length >= 24) throw new Error('Use at most 24 plots per script.');
      const horizontal = call.name === 'hline';
      const get = argumentsFor(call, [
        horizontal ? 'price' : 'series',
        'title',
        'color',
        horizontal ? 'linestyle' : 'linewidth',
        horizontal ? 'linewidth' : 'style',
      ]);
      const values = series(get(horizontal ? 'price' : 'series'));
      const style = get('style', 'plot.style_line');
      const color = asString(
        get('color', palette[layer.traces.length % palette.length]),
        'Color',
      );
      if (!/^#[\da-f]{6}(?:[\da-f]{2})?$/i.test(color))
        throw new Error('Use a Pine color constant or hex color.');
      layer.traces.push({
        values,
        label: asString(get('title', `Plot ${layer.traces.length + 1}`), 'Plot title'),
        color,
        histogram: style === 'plot.style_histogram' || style === 'plot.style_columns',
        style: style === 'plot.style_circles' ? 'dots' : undefined,
      });
      return;
    }
    if (
      strategy &&
      ['strategy.entry', 'strategy.close', 'strategy.close_all'].includes(call.name)
    ) {
      if (orders.length >= 40) throw new Error('Use at most 40 order instructions.');
      const entry = call.name === 'strategy.entry',
        all = call.name === 'strategy.close_all';
      const get = argumentsFor(call, entry ? ['id', 'direction'] : all ? [] : ['id'], [
        'comment',
      ]);
      const id = all ? undefined : asString(get('id'), 'Order ID');
      const direction = entry ? get('direction') : undefined;
      if (entry && direction !== 'strategy.long' && direction !== 'strategy.short')
        throw new Error('Use strategy.long or strategy.short.');
      orders.push({
        id,
        type: entry ? 'entry' : 'close',
        side: entry ? (direction === 'strategy.long' ? 1 : -1) : undefined,
        condition: condition ?? series(1),
      });
      return;
    }
    throw new Error(`Unsupported statement "${call.name}".`);
  }

  const blocks: { indent: number; condition: Series; body?: number }[] = [];
  let opening: number | undefined;
  for (const statement of program) {
    const { line, indent, text } = statement;
    try {
      if (opening !== undefined && indent <= opening)
        throw new Error('Indent the body of the if block.');
      const enters = opening !== undefined;
      opening = undefined;
      while (blocks.length && indent <= blocks.at(-1)!.indent) blocks.pop();
      const parent = blocks.at(-1);
      if (indent && !parent) throw new Error('Unexpected indentation.');
      if (parent) {
        if (enters) parent.body = indent;
        else if (indent !== parent.body) throw new Error('Unexpected indentation.');
      }
      if (text.startsWith('if ')) {
        if (!declared) throw new Error('Start with indicator() or strategy().');
        const condition = series(evaluate(parseExpression(text.slice(3))));
        blocks.push({
          indent,
          condition: parent
            ? condition.map((v, i) => +(truth(v) && truth(parent.condition[i])))
            : condition,
        });
        opening = indent;
        continue;
      }
      const assignment = text.match(
        /^(?:(?:const|simple|series)\s+)?(?:(?:float|int|bool|string|color)\s+)?([a-zA-Z_]\w*|\[\s*\w+(?:\s*,\s*\w+)+\s*\])\s*=(?!=)\s*(.+)$/,
      );
      if (assignment) {
        if (!declared) throw new Error('Start with indicator() or strategy().');
        if (parent) throw new Error('Assignments inside if blocks are unsupported.');
        const names = assignment[1].match(/\w+/g);
        if (!names?.[0]) throw new Error('Expected an assignment name.');
        const value = evaluate(parseExpression(assignment[2]));
        if (names.length > 1) {
          if (!isTuple(value) || names.length !== value.length)
            throw new Error('Tuple size does not match the assignment.');
          names.forEach((name, i) => {
            if (name !== '_') env.set(name, value[i]);
          });
        } else {
          if (isTuple(value)) throw new Error('Assign a tuple result to multiple names.');
          env.set(names[0], value);
        }
        continue;
      }
      const expression = parseExpression(text);
      if (expression.kind !== 'call')
        throw new Error('Expected an assignment, plot, or strategy instruction.');
      execute(expression, parent?.condition);
    } catch (error) {
      throw new Error(
        `Line ${line}: ${error instanceof Error ? error.message : 'Invalid expression.'}`,
      );
    }
  }
  if (opening !== undefined)
    throw new Error(`Line ${program.at(-1)?.line}: Add an indented if body.`);
  if (!declared) throw new Error('Start with indicator() or strategy().');
  if (!strategy && !layer.traces.length)
    throw new Error('Add a plot() or hline() to display this indicator.');
  return {
    title: layer.label,
    layer,
    report: strategy
      ? simulate(
          bars,
          orders,
          onClose,
          isCalendar(interval) ? undefined : seconds[interval] * 1000,
        )
      : undefined,
  };
}
