// Values, argument handling and the registry shape shared by the Pine interpreter and its functions.
import type { Bar, Interval } from '../market.ts';
import type { Expression } from './pine-parser.ts';
import type { Layer, MarketEvents, Series, Trace } from './studies.ts';

/** A color that changes from candle to candle; '' hides that candle. */
export type Colors = { colors: string[] };
/** Handle returned by `plot()` and `hline()` so `fill()` can reference it. */
export type PlotRef = { plot: Trace };
export type Value = number | string | Series | Series[] | Colors | PlotRef;
export type Call = Extract<Expression, { kind: 'call' }>;

export const isSeries = (v: Value): v is Series =>
  Array.isArray(v) && (v.length === 0 || typeof v[0] === 'number');
export const isTuple = (v: Value): v is Series[] => Array.isArray(v) && Array.isArray(v[0]);
export const isColors = (v: Value): v is Colors => typeof v === 'object' && 'colors' in v;
export const isPlot = (v: Value): v is PlotRef => typeof v === 'object' && 'plot' in v;
export const truth = (v: number) => Number.isFinite(v) && v !== 0;
export const hexColor = /^#[\da-f]{6}(?:[\da-f]{2})?$/i;

export type Context = {
  bars: Bar[];
  interval: Interval;
  /** True for formulas stored in the indicator catalog, which may use `ats.*` functions. */
  catalog: boolean;
  catalogColor?: string;
  events?: MarketEvents;
  layer: Layer;
  charge: (cost: number) => void;
  warn: (message: string) => void;
  number: (v: Value, name: string, min?: number, max?: number) => number;
  string: (v: Value, name: string) => string;
  length: (v: Value, min?: number) => number;
  series: (v: Value) => Series;
  flags: (v: Value) => boolean[];
  pair: (a: Value, b: Value, operation: (a: number, b: number) => number) => Value;
  variable: (name: string) => Value | undefined;
};

export type Arguments = (key: string, fallback?: Value) => Value;
export type Signature = {
  /** Parameters that may be passed by position, in Pine's order. */
  keys: string[];
  /** Parameters that may only be passed by name. */
  named?: string[];
  /** Pick other positional keys for short forms such as `ta.highest(length)`. */
  positional?: (count: number) => string[] | undefined;
};
export type PineFunction = Signature & { run: (get: Arguments, context: Context) => Value };

export function colorValue(v: Value, name = 'Color'): { color?: string; colors?: string[] } {
  if (isColors(v)) return { colors: v.colors };
  if (typeof v === 'number' && Number.isNaN(v)) return { color: '' };
  if (typeof v !== 'string' || !hexColor.test(v)) throw new Error(`${name}: use a Pine color constant or hex color.`);
  return { color: v };
}

export function transparency(color: string, transparent: number) {
  if (!color) return '';
  const alpha = Math.round(255 * (1 - transparent / 100));
  return color.slice(0, 7) + alpha.toString(16).padStart(2, '0');
}
