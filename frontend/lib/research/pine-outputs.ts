// Statements that draw: plot(), hline(), fill() and the catalog's price levels and volume profile.
import {
  plotTypes, type PlotDash, type PlotType, type PlotWidth, type Profile, type ProfileRange, type Trace,
} from './studies.ts';
import {
  colorValue, isPlot, transparency, truth,
  type Arguments, type Context, type Signature, type Value,
} from './pine-runtime.ts';

export const constants = new Set([
  'strategy.long', 'strategy.short',
  'plot.style_line', 'plot.style_linebr', 'plot.style_stepline', 'plot.style_area',
  'plot.style_histogram', 'plot.style_columns', 'plot.style_circles',
  'hline.style_solid', 'hline.style_dashed', 'hline.style_dotted',
  'display.all', 'display.none',
  'format.inherit', 'format.price', 'format.volume', 'format.percent',
]);

export const palette = ['#345dd5', '#bd403f', '#087d70', '#a35317', '#7549bc', '#138194'];

export type Output = Signature & {
  catalog?: boolean;
  run: (get: Arguments, context: Context) => Value | void;
};

const flag = (get: Arguments, context: Context, name: string, fallback: number) =>
  truth(context.number(get(name, fallback), name));

function uniqueKey(wanted: string, used: { key: string }[]) {
  let key = wanted;
  for (let i = 2; used.some((item) => item.key === key); i++) key = `${wanted} #${i}`;
  return key;
}

function lineWidth(get: Arguments, context: Context): PlotWidth | undefined {
  const value = get('linewidth', 0);
  const width = context.number(value, 'Line width', 0, 20);
  return width ? (Math.min(4, Math.max(1, Math.round(width))) as PlotWidth) : undefined;
}

function dashOf(value: Value, context: Context): PlotDash {
  const style = context.string(value, 'Line style').replace('hline.style_', '');
  if (style !== 'solid' && style !== 'dashed' && style !== 'dotted') throw new Error('Use an hline.style_* line style.');
  return style;
}

function addTrace(context: Context, trace: Trace) {
  const limit = context.catalog ? 64 : 24;
  if (context.layer.traces.length >= limit) throw new Error(`Use at most ${limit} plots per script.`);
  context.layer.traces.push(trace);
  return { plot: trace };
}

const nextColor = (context: Context) =>
  (!context.layer.traces.length && context.catalogColor) || palette[context.layer.traces.length % palette.length];

const plot: Output = {
  keys: ['series', 'title', 'color', 'linewidth', 'style', 'trackprice', 'histbase', 'offset'],
  named: ['display', 'ats_key', 'ats_price_label'],
  run(get, context) {
    const label = context.string(get('title', `Plot ${context.layer.traces.length + 1}`), 'Plot title');
    const style = context.string(get('style', 'plot.style_line'), 'Plot style');
    const type = style === 'plot.style_linebr' ? 'line' : style.replace('plot.style_', '');
    if (!plotTypes.includes(type as PlotType)) throw new Error(`Unsupported plot style "${style}".`);
    const source = context.series(get('series'));
    const offset = context.number(get('offset', 0), 'Offset', -1000, 1000);
    if (!Number.isInteger(offset)) throw new Error('Offset must be an integer.');
    const coloring = colorValue(get('color', nextColor(context)), 'Plot color');
    const fallback = coloring.colors?.findLast(Boolean) ?? coloring.color ?? '';
    const shift = <T>(values: T[], missing: T) =>
      offset ? values.map((_, i) => values[i - offset] ?? missing) : values;
    const ahead = <T>(values: T[], missing: T) =>
      Array.from({ length: offset }, (_, j) => values[values.length - offset + j] ?? missing);
    const values = shift(source, NaN);
    const colors = coloring.colors && shift(coloring.colors, '');
    const future = offset > 0 && source.length
      ? { values: ahead(source, NaN), ...(coloring.colors && { colors: ahead(coloring.colors, '') }) }
      : undefined;
    const breaks = style === 'plot.style_linebr'
      ? values.map((v, i) => Number.isFinite(v) && !Number.isFinite(i + 1 < values.length ? values[i + 1] : future?.values[0] ?? 0))
      : undefined;
    const base = get('histbase', 0);
    return addTrace(context, {
      key: uniqueKey(context.string(get('ats_key', label), 'Plot key'), context.layer.traces),
      label,
      values,
      color: fallback || context.catalogColor || palette[0],
      colors,
      type: type as PlotType,
      breaks,
      future,
      hidden: context.string(get('display', 'display.all'), 'Display') === 'display.none' || undefined,
      histogramBase: context.number(base, 'Histogram base') || undefined,
      priceLabel: flag(get, context, 'ats_price_label', 0) || undefined,
      width: lineWidth(get, context),
    });
  },
};

const hline: Output = {
  keys: ['price', 'title', 'color', 'linestyle', 'linewidth'],
  named: ['display', 'ats_key'],
  run(get, context) {
    const label = context.string(get('title', `Level ${context.layer.traces.length + 1}`), 'Line title');
    const price = context.number(get('price'), 'Line price');
    const color = colorValue(get('color', '#787b86'), 'Line color').color ?? '#787b86';
    return addTrace(context, {
      key: uniqueKey(context.string(get('ats_key', label), 'Line key'), context.layer.traces),
      label,
      values: context.series(price),
      color,
      type: 'line',
      guide: true,
      hidden: context.string(get('display', 'display.all'), 'Display') === 'display.none' || undefined,
      dash: dashOf(get('linestyle', 'hline.style_dashed'), context),
      width: lineWidth(get, context),
    });
  },
};

const fill: Output = {
  keys: ['plot1', 'plot2', 'color', 'title'],
  named: ['fillgaps', 'display', 'ats_key'],
  run(get, context) {
    const first = get('plot1'), second = get('plot2');
    if (!isPlot(first) || !isPlot(second)) throw new Error('fill() needs two plot() or hline() results.');
    if (context.string(get('display', 'display.all'), 'Display') === 'display.none') return;
    const fills = (context.layer.fills ??= []);
    if (fills.length >= 24) throw new Error('Use at most 24 fills per script.');
    const coloring = colorValue(get('color', transparency(first.plot.color, 90)), 'Fill color');
    const label = context.string(get('title', `Fill ${fills.length + 1}`), 'Fill title');
    const [a, b] = [first.plot, second.plot];
    const future = a.future || b.future ? (() => {
      const size = Math.max(a.future?.values.length ?? 0, b.future?.values.length ?? 0);
      const pad = (trace: Trace) => Array.from({ length: size }, (_, i) =>
        trace.future?.values[i] ?? (trace.guide ? trace.values[0] : NaN));
      return { upper: pad(a), lower: pad(b) };
    })() : undefined;
    fills.push({
      key: uniqueKey(context.string(get('ats_key', label), 'Fill key'), fills),
      label,
      upper: a.values,
      lower: b.values,
      color: coloring.color ?? coloring.colors?.findLast(Boolean) ?? transparency(a.color, 90),
      colors: coloring.colors,
      fillGaps: flag(get, context, 'fillgaps', 0) || undefined,
      future,
    });
  },
};

const level: Output = {
  catalog: true,
  keys: ['price', 'title', 'color', 'linestyle', 'linewidth'],
  named: ['ats_key', 'ats_price_label'],
  run(get, context) {
    const levels = (context.layer.levels ??= []);
    if (levels.length >= 64) throw new Error('Use at most 64 price levels.');
    const label = context.string(get('title', `Level ${levels.length + 1}`), 'Level title');
    const price = context.series(get('price')).at(-1) ?? NaN;
    const key = uniqueKey(context.string(get('ats_key', label), 'Level key'), levels);
    const color = colorValue(get('color', context.catalogColor ?? palette[0]), 'Level color').color ?? '';
    const dash = dashOf(get('linestyle', 'hline.style_dashed'), context);
    const width = lineWidth(get, context);
    const priceLabel = flag(get, context, 'ats_price_label', 0);
    if (Number.isFinite(price) && color) levels.push({ key, label, price, color, dash, width, priceLabel });
  },
};

function choice<T extends string>(value: Value, context: Context, name: string, options: Record<string, T>) {
  const text = context.string(value, name);
  if (!Object.hasOwn(options, text)) throw new Error(`${name} must be one of: ${Object.keys(options).join(', ')}.`);
  return options[text];
}

const volumeProfile: Output = {
  catalog: true,
  keys: [],
  named: [
    'rows', 'row_layout', 'row_size', 'range', 'lookback', 'volume', 'value_area', 'width',
    'placement', 'show_rows', 'show_poc', 'show_value_area', 'up_color', 'down_color',
    'value_up_color', 'value_down_color', 'poc_color', 'edge_color',
  ],
  run(get, context) {
    if (context.layer.profile) throw new Error('Use one volume profile per indicator.');
    const color = (name: string, fallback: string) => colorValue(get(name, fallback), name).color ?? fallback;
    const byPrice = choice<'count' | 'price'>(get('row_layout', 'Number of rows'), context, 'Row layout',
      { 'Number of rows': 'count', 'Price per row': 'price' }) === 'price';
    const profile: Profile = {
      key: 'profile',
      label: context.layer.label,
      rows: context.length(get('rows', 24)),
      rowSize: byPrice ? context.number(get('row_size', 1), 'Row size', 0.000001) : undefined,
      range: choice<ProfileRange>(get('range', 'Visible range'), context, 'Range',
        { 'Visible range': 'visible', 'All loaded candles': 'all', 'Last candles': 'last' }),
      lookback: context.length(get('lookback', 100)),
      volume: choice<Profile['volume']>(get('volume', 'Up/Down'), context, 'Volume',
        { Total: 'total', 'Up/Down': 'updown', Delta: 'delta' }),
      valueArea: context.number(get('value_area', 70), 'Value area percentage', 0, 100),
      width: context.number(get('width', 30), 'Width percentage', 1, 100),
      placement: choice<Profile['placement']>(get('placement', 'Right'), context, 'Placement',
        { Left: 'left', Right: 'right' }),
      showRows: flag(get, context, 'show_rows', 1),
      showPoc: flag(get, context, 'show_poc', 1),
      showValueArea: flag(get, context, 'show_value_area', 1),
      colors: {
        up: color('up_color', '#26a69a'), down: color('down_color', '#ef5350'),
        valueUp: color('value_up_color', '#26a69a'), valueDown: color('value_down_color', '#ef5350'),
        poc: color('poc_color', '#ff5252'), edge: color('edge_color', '#2962ff'),
      },
    };
    context.layer.profile = profile;
  },
};

export const outputs: Record<string, Output> = {
  plot, hline, fill, 'ats.level': level, 'ats.volume_profile': volumeProfile,
};
