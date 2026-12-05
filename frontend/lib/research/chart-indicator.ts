// Turns a catalog row plus a user's saved preferences into a drawable layer. Everything about an
// indicator's settings is read from the row, so new indicators need no code here.
import { intervals, seconds, type Bar, type Interval } from '../market.ts';
import { runPine } from './pine.ts';
import { projectLayer, resample } from './timeframe.ts';
import {
  calendarAnchors, candleSources, eventAnchors, isEventAnchor, plotTypes,
  type InputField, type InputType, type Layer, type MarketEvents, type PlotDash, type PlotType,
  type PlotWidth, type Study,
} from './studies.ts';

export type InputValue = number | boolean | string;
export type PlotStyle = {
  hidden?: boolean;
  color?: string;
  width?: PlotWidth;
  dash?: PlotDash;
  type?: PlotType;
  priceLabel?: boolean;
};
export type IndicatorPreferences = {
  inputs?: Record<string, InputValue>;
  styles?: Record<string, PlotStyle>;
  precision?: number;
  intervals?: Interval[];
};
export type Environment = { events?: MarketEvents };

const option = (value: string, label: string = value) => ({ value, label });
const builtInOptions: Partial<Record<InputType, { value: string; label: string }[]>> = {
  source: candleSources.map(([value, label]) => option(value, label)),
  timeframe: [option('chart', 'Chart'), ...intervals.map((value) => option(value))],
  anchor: [...calendarAnchors, ...Object.keys(eventAnchors)].map((value) => option(value)),
};
const color = /^#[\da-f]{6}$/i;

function inputType(value: InputValue, field: InputField | undefined): InputType {
  if (field?.type) return field.type;
  if (field?.options?.length) return 'select';
  if (typeof value === 'boolean') return 'bool';
  if (typeof value === 'string') return 'text';
  return Number.isInteger(value) && Number.isInteger(field?.step ?? 1) ? 'int' : 'float';
}

export function indicatorInputs(study: Study) {
  const values: Record<string, unknown> = {
    ...study.parameters,
    ...(study.length === undefined ? {} : { length: study.length }),
    ...(study.multiplier === undefined ? {} : { multiplier: study.multiplier }),
  };
  // The order of `inputs` in the catalog is the order of the settings dialog.
  const keys = new Set([...Object.keys(study.inputs ?? {}), ...Object.keys(values)]);
  return [...keys].flatMap((key) => {
    const value = values[key];
    if (typeof value !== 'number' && typeof value !== 'boolean' && typeof value !== 'string') return [];
    const field = study.inputs?.[key];
    const type = inputType(value, field);
    const listed = Array.isArray(field?.options)
      ? field.options.filter((item) => typeof item?.label === 'string' && typeof item?.value === 'string')
      : undefined;
    return [{
      key,
      value,
      type,
      label: typeof field?.label === 'string' ? field.label : key.replaceAll('_', ' '),
      min: field?.min,
      max: field?.max,
      step: field?.step ?? (type === 'int' ? 1 : undefined),
      options: listed?.length ? listed : builtInOptions[type],
      group: field?.group,
      when: field?.when,
      summary: field?.summary === true,
      help: field?.help,
      wait: field?.wait,
      toggle: field?.toggle,
    }];
  });
}
export type IndicatorInput = ReturnType<typeof indicatorInputs>[number];

export function validInput(field: IndicatorInput, value: unknown): value is InputValue {
  if (typeof field.value === 'number') {
    return typeof value === 'number' && Number.isFinite(value) &&
      (field.min === undefined || value >= field.min) &&
      (field.max === undefined || value <= field.max) &&
      (field.type !== 'int' || Number.isInteger(value));
  }
  if (typeof field.value === 'boolean') return typeof value === 'boolean';
  if (typeof value !== 'string') return false;
  if (field.type === 'color') return color.test(value);
  return field.options ? field.options.some((item) => item.value === value) : value.length <= 200;
}

/** Parameter values in effect: catalog defaults overridden by valid saved settings. */
export function indicatorValues(study: Study, preferences?: IndicatorPreferences) {
  return Object.fromEntries(indicatorInputs(study).map((field) => {
    const changed = preferences?.inputs?.[field.key];
    return [field.key, validInput(field, changed) ? changed : field.value];
  })) as Record<string, InputValue>;
}

export const inputEnabled = (field: IndicatorInput, values: Record<string, InputValue>) =>
  Object.entries(field.when ?? {}).every(([key, allowed]) => allowed.includes(values[key]));

/** The settings worth showing beside the indicator's name, such as "20 close". */
export function indicatorSummary(study: Study, preferences?: IndicatorPreferences) {
  const values = indicatorValues(study, preferences);
  return indicatorInputs(study)
    .filter((field) => field.summary && inputEnabled(field, values) && values[field.key] !== 'chart')
    .map((field) => String(values[field.key]))
    .join(' ');
}

export function needsEvents(study: Study, preferences?: IndicatorPreferences) {
  const values = indicatorValues(study, preferences);
  return indicatorInputs(study).some((field) => field.type === 'anchor' && isEventAnchor(values[field.key]));
}

export function calculateIndicator(
  study: Study, bars: Bar[], interval: Interval,
  preferences?: IndicatorPreferences, environment?: Environment,
): Layer {
  const parameters: Record<string, unknown> = { ...study.parameters, ...indicatorValues(study, preferences) };
  const run = (candles: Bar[], width: Interval): Layer => {
    const { layer } = runPine(study.formula, candles, width, {
      color: study.color, parameters, events: environment?.events,
    });
    return {
      ...layer,
      id: study.id,
      ...(study.bounds && { bounds: study.bounds }),
      ...(layer.profile && { profile: { ...layer.profile, label: study.short } }),
    };
  };
  const field = indicatorInputs(study).find((item) => item.type === 'timeframe');
  const target = field && (parameters[field.key] as Interval | 'chart');
  if (!target || target === 'chart' || target === interval) return run(bars, interval);
  const note = (layer: Layer, message: string) => ({ ...layer, warnings: [...(layer.warnings ?? []), message] });
  if (seconds[target] <= seconds[interval]) {
    return note(run(bars, interval),
      `The ${target} calculation timeframe is not above the ${interval} chart, so chart candles are used.`);
  }
  const larger = resample(bars, interval, target);
  const wait = field.wait ? parameters[field.wait] !== false : true;
  const layer = projectLayer(run(larger.bars, target), larger.owner, larger.lastClosed, wait);
  const plotted = layer.traces.filter((trace) => !trace.guide && !trace.hidden);
  return plotted.length && !plotted.some((trace) => trace.values.some(Number.isFinite))
    ? note(layer, `The loaded candles make only ${larger.bars.length} ${target} candles, too few for this setting. Scroll back for more history.`)
    : layer;
}

const drawnAsLine = (type: PlotType) => type === 'line' || type === 'stepline' || type === 'area';

export function indicatorPlots(layer: Layer) {
  return [
    ...layer.traces.filter((trace) => !trace.hidden).map((trace) => ({
      key: `trace:${trace.key}`, label: trace.label, color: trace.color,
      perCandle: !!trace.colors,
      line: !!trace.guide || drawnAsLine(trace.type),
      type: trace.guide ? undefined : trace.type,
      width: trace.width ?? 1,
      dash: trace.dash ?? ('solid' as PlotDash),
      priceLabel: trace.guide ? undefined : !!trace.priceLabel,
    })),
    ...(layer.levels ?? []).map((level) => ({
      key: `level:${level.key}`, label: level.label, color: level.color,
      perCandle: false, line: true, type: undefined,
      width: level.width ?? 1, dash: level.dash, priceLabel: !!level.priceLabel,
    })),
    ...(layer.fills ?? []).map((fill) => ({
      key: `fill:${fill.key}`, label: fill.label, color: fill.color,
      perCandle: !!fill.colors, line: false, type: undefined,
      width: undefined, dash: undefined, priceLabel: undefined,
    })),
    ...(layer.profile ? [{
      key: 'profile', label: layer.profile.label, color: undefined,
      perCandle: false, line: false, type: undefined,
      width: undefined, dash: undefined, priceLabel: undefined,
    }] : []),
  ];
}

/** Saved styles keyed the current way, including ones saved as `trace:<position>:<label>`. */
export function savedStyles(layer: Layer, styles: IndicatorPreferences['styles']) {
  const result: NonNullable<IndicatorPreferences['styles']> = {};
  for (const plot of indicatorPlots(layer)) {
    const kind = plot.key.split(':')[0];
    const legacy = Object.keys(styles ?? {}).find((key) =>
      new RegExp(`^${kind}:\\d+:`).test(key) && key.endsWith(`:${plot.label}`));
    const style = styles?.[plot.key] ?? (legacy ? styles?.[legacy] : undefined);
    if (style) result[plot.key] = style;
  }
  return result;
}

export function styleIndicator(
  layer: Layer, styles: IndicatorPreferences['styles'], precision?: number,
): Layer {
  const saved = savedStyles(layer, styles);
  const plotStyle = (key: string) => {
    const style = saved[key];
    return {
      hidden: style?.hidden === true,
      color: typeof style?.color === 'string' && color.test(style.color) ? style.color : undefined,
      width: style?.width && [1, 2, 3, 4].includes(style.width) ? style.width : undefined,
      dash: style?.dash && ['solid', 'dashed', 'dotted'].includes(style.dash) ? style.dash : undefined,
      type: style?.type && plotTypes.includes(style.type) ? style.type : undefined,
      priceLabel: typeof style?.priceLabel === 'boolean' ? style.priceLabel : undefined,
    };
  };
  const traces = layer.traces.map((trace) => {
    const style = plotStyle(`trace:${trace.key}`);
    return {
      ...trace,
      hidden: trace.hidden || style.hidden || undefined,
      color: style.color ?? trace.color,
      colors: style.color ? undefined : trace.colors,
      future: trace.future && style.color ? { values: trace.future.values } : trace.future,
      width: style.width ?? trace.width,
      dash: style.dash ?? trace.dash,
      type: style.type ?? trace.type,
      priceLabel: style.priceLabel ?? trace.priceLabel,
    };
  });
  const levels = layer.levels?.flatMap((level) => {
    const style = plotStyle(`level:${level.key}`);
    return style.hidden ? [] : [{
      ...level,
      color: style.color ?? level.color,
      width: style.width ?? level.width,
      dash: style.dash ?? level.dash,
      priceLabel: style.priceLabel ?? level.priceLabel,
    }];
  });
  const fills = layer.fills?.flatMap((fill) => {
    const style = plotStyle(`fill:${fill.key}`);
    if (style.hidden) return [];
    if (!style.color) return [fill];
    // A chosen color keeps the fill's transparency.
    return [{ ...fill, color: style.color + (fill.color.slice(7) || '26'), colors: undefined }];
  });
  return {
    ...layer,
    traces,
    levels,
    fills,
    precision: Number.isInteger(precision) && precision! >= 0 && precision! <= 8 ? precision : layer.precision,
    profile: plotStyle('profile').hidden ? undefined : layer.profile,
  };
}

export function indicatorVisible(preferences: IndicatorPreferences | undefined, interval: Interval) {
  return !Array.isArray(preferences?.intervals) || preferences.intervals.includes(interval);
}
