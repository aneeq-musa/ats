import { isCalendar, seconds, type Bar, type Interval } from '../market.ts';
import { parseExpression, statements, type Expression } from './pine-parser.ts';
import { simulate, type Backtest, type Order } from './pine-backtest.ts';
import { catalogFunctions, pineFunctions } from './pine-functions.ts';
import { constants, outputs } from './pine-outputs.ts';
import {
  colorValue, hexColor, isColors, isPlot, isSeries, isTuple, truth,
  type Arguments, type Call, type Context, type Signature, type Value,
} from './pine-runtime.ts';
import {
  candleSource, candleSources, trueRange, type Layer, type LayerFormat, type MarketEvents, type Series,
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

type Result = { title: string; layer: Layer; report?: Backtest };
export type CatalogInputs = { color: string; parameters: Record<string, unknown>; events?: MarketEvents };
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

export function runPine(
  source: string,
  bars: Bar[],
  interval: Interval,
  catalog?: CatalogInputs,
): Result {
  const program = statements(source);
  if (!program.length) throw new Error('Paste a Pine indicator or strategy to begin.');
  const env = new Map<string, Value>([
    ...candleSources.map(([key]): [string, Series] => [key, candleSource(bars, key)]),
    ['bar_index', bars.map((_, i) => i)],
    ['last_bar_index', bars.length - 1],
    ['true', 1],
    ['false', 0],
    ['na', NaN],
  ]);
  if (catalog) {
    env.set('indicator_color', catalog.color);
    for (const [name, value] of Object.entries(catalog.parameters)) {
      if (!/^[a-zA-Z_]\w*$/.test(name) || env.has(name))
        throw new Error(`Invalid indicator parameter "${name}".`);
      if (typeof value === 'boolean') env.set(name, Number(value));
      else if (typeof value === 'string' || (typeof value === 'number' && Number.isFinite(value)))
        env.set(name, value);
      else throw new Error(`Indicator parameter "${name}" must be a number, boolean, or text.`);
    }
  }
  const layer: Layer = { id: 'pine', label: '', overlay: false, traces: [] };
  const orders: Order[] = [];
  let strategy = false,
    onClose = false,
    declared = false,
    work = 0;
  // Catalog formulas are maintained alongside the app, so long histories get more headroom.
  const limit = catalog ? 600000000 : 35000000;

  const context: Context = {
    bars,
    interval,
    catalog: !!catalog,
    catalogColor: catalog?.color,
    events: catalog?.events,
    layer,
    charge(cost) {
      work += cost;
      if (work > limit) throw new Error('Script exceeds the calculation limit for this window.');
    },
    warn(message) {
      if (!layer.warnings?.includes(message)) (layer.warnings ??= []).push(message);
    },
    number(v, name, min = -Infinity, max = Infinity) {
      if (typeof v !== 'number' || !Number.isFinite(v) || v < min || v > max)
        throw new Error(
          `${name} must be a number${Number.isFinite(max) ? ` from ${min} to ${max}` : Number.isFinite(min) ? ` of at least ${min}` : ''}.`,
        );
      return v;
    },
    string(v, name) {
      if (typeof v !== 'string') throw new Error(`${name} must be text.`);
      return v;
    },
    length(v, min = 1) {
      const n = context.number(v, 'Length or lookback', min, 1000);
      if (!Number.isInteger(n)) throw new Error('Length or lookback must be an integer.');
      return n;
    },
    series(v) {
      if (isSeries(v)) return v;
      // A reference line can be used wherever its value is expected.
      if (isPlot(v)) return v.plot.values;
      if (typeof v !== 'number') throw new Error('Expected a numeric or boolean series.');
      context.charge(bars.length);
      return bars.map(() => v);
    },
    flags: (v) => context.series(v).map(truth),
    pair(a, b, operation) {
      if (typeof a === 'number' && typeof b === 'number') return operation(a, b);
      const x = context.series(a),
        y = context.series(b);
      return x.map((v, i) => operation(v, y[i]));
    },
    variable: (name) => (name === 'ta.tr' ? trueRange(bars, false) : env.get(name)),
  };

  function argumentsFor(call: Call, signature: Signature): Arguments {
    const args = new Map<string, Value>();
    const keys = signature.positional?.(call.args.filter((arg) => !arg.key).length) ?? signature.keys;
    const allowed = [...signature.keys, ...(signature.named ?? [])];
    let i = 0,
      named = false;
    for (const arg of call.args) {
      if (arg.key) named = true;
      else if (named) throw new Error('Use positional arguments before named arguments.');
      const key = arg.key ?? keys[i++];
      if (!key || !allowed.includes(key))
        throw new Error(`Unsupported argument "${key ?? i}" for ${call.name}.`);
      if (!catalog && key.startsWith('ats_'))
        throw new Error(`Unsupported argument "${key}" for ${call.name}.`);
      if (args.has(key)) throw new Error(`Duplicate argument "${key}".`);
      args.set(key, evaluate(arg.expression));
    }
    return (key, fallback) => {
      const value = args.get(key) ?? fallback;
      if (value === undefined) throw new Error(`${call.name} requires "${key}".`);
      return value;
    };
  }

  function choose(condition: Value, yes: Value, no: Value): Value {
    if (typeof condition === 'number') return truth(condition) ? yes : no;
    const test = context.series(condition);
    const textual = (v: Value) => typeof v === 'string' || isColors(v);
    if (textual(yes) || textual(no)) {
      const at = (v: Value) => {
        const { color, colors: list } = colorValue(v);
        return (i: number) => list?.[i] ?? color ?? '';
      };
      const a = at(yes), b = at(no);
      return { colors: test.map((v, i) => (truth(v) ? a(i) : b(i))) };
    }
    const a = context.series(yes), b = context.series(no);
    return test.map((v, i) => (truth(v) ? a[i] : b[i]));
  }

  function evaluate(node: Expression): Value {
    context.charge(bars.length);
    switch (node.kind) {
      case 'number':
      case 'string':
        return node.value;
      case 'name': {
        const value = context.variable(node.value);
        if (value !== undefined) return value;
        if (node.value.startsWith('color.') && colors.has(node.value.slice(6)))
          return colors.get(node.value.slice(6))!;
        if (hexColor.test(node.value) || constants.has(node.value)) return node.value;
        throw new Error(`Unknown or unsupported name "${node.value}".`);
      }
      case 'history': {
        const values = context.series(evaluate(node.value)),
          n = context.length(evaluate(node.offset), 0);
        return values.map((_, i) => values[i - n] ?? NaN);
      }
      case 'unary': {
        const value = evaluate(node.value);
        return context.pair(value, 0, (v) =>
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
        return context.pair(
          left,
          right,
          ['<', '>', '<=', '>=', '==', '!='].includes(op)
            ? (a, b) => (Number.isFinite(a) && Number.isFinite(b) ? operation(a, b) : 0)
            : operation,
        );
      }
      case 'choose':
        return choose(evaluate(node.condition), evaluate(node.yes), evaluate(node.no));
      case 'call':
        return functionValue(node);
    }
  }
  function functionValue(call: Call): Value {
    const { name } = call;
    const fn = Object.hasOwn(pineFunctions, name) ? pineFunctions[name]
      : catalog && Object.hasOwn(catalogFunctions, name) ? catalogFunctions[name] : undefined;
    if (!fn) {
      if (Object.hasOwn(outputs, name)) throw new Error(`Use ${name}() as its own statement.`);
      throw new Error(`Unsupported function "${name}".`);
    }
    return fn.run(argumentsFor(call, fn), context);
  }
  function draw(call: Call, condition: Series | undefined) {
    const output = outputs[call.name];
    if (!declared) throw new Error('Start with indicator() or strategy().');
    if (condition) throw new Error('Put plots outside conditional blocks.');
    return output.run(argumentsFor(call, output), context);
  }
  const isOutput = (name: string) =>
    Object.hasOwn(outputs, name) && (!!catalog || !outputs[name].catalog);

  function declare(call: Call, condition: Series | undefined) {
    if (declared || condition)
      throw new Error('Use one declaration at the start of the script.');
    strategy = call.name === 'strategy';
    if (strategy && catalog) throw new Error('Catalog formulas must use indicator().');
    const get = argumentsFor(call, {
      keys: ['title', 'shorttitle', 'overlay', 'format', 'precision'],
      named: strategy ? ['process_orders_on_close'] : ['ats_replaces'],
    });
    layer.label = context.string(get('title'), 'Script title').trim() || 'Untitled script';
    layer.overlay = !!context.number(get('overlay', 0), 'Overlay', 0, 1);
    onClose = !!context.number(get('process_orders_on_close', 0), 'Process orders on close', 0, 1);
    const format = context.string(get('format', 'format.inherit'), 'Format').replace('format.', '');
    if (format !== 'inherit') layer.format = format as LayerFormat;
    const precision = context.number(get('precision', -1), 'Precision', -1, 8);
    if (precision >= 0) layer.precision = Math.round(precision);
    if (catalog) layer.replaces = context.string(get('ats_replaces', ''), 'Replaced element') || undefined;
    declared = true;
  }

  function execute(call: Call, condition: Series | undefined) {
    if (call.name === 'indicator' || call.name === 'strategy') return declare(call, condition);
    if (!declared) throw new Error('Start with indicator() or strategy().');
    if (isOutput(call.name)) return void draw(call, condition);
    if (
      strategy &&
      ['strategy.entry', 'strategy.close', 'strategy.close_all'].includes(call.name)
    ) {
      if (orders.length >= 40) throw new Error('Use at most 40 order instructions.');
      const entry = call.name === 'strategy.entry',
        all = call.name === 'strategy.close_all';
      const get = argumentsFor(call, {
        keys: entry ? ['id', 'direction'] : all ? [] : ['id'], named: ['comment'],
      });
      const id = all ? undefined : context.string(get('id'), 'Order ID');
      const direction = entry ? get('direction') : undefined;
      if (entry && direction !== 'strategy.long' && direction !== 'strategy.short')
        throw new Error('Use strategy.long or strategy.short.');
      orders.push({
        id,
        type: entry ? 'entry' : 'close',
        side: entry ? (direction === 'strategy.long' ? 1 : -1) : undefined,
        condition: condition ?? context.series(1),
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
        const condition = context.series(evaluate(parseExpression(text.slice(3))));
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
        const parsed = parseExpression(assignment[2]);
        // plot() and hline() return a handle that fill() can use.
        const value = parsed.kind === 'call' && isOutput(parsed.name)
          ? draw(parsed, undefined)
          : evaluate(parsed);
        if (value === undefined) throw new Error('That statement does not return a value.');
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
  if (!strategy && !catalog && !layer.traces.length)
    throw new Error('Add a plot() or hline() to display this indicator.');
  if (catalog && !program.some(({ text }) => /\b(plot|hline|ats\.level|ats\.volume_profile)\s*\(/.test(text)))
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
