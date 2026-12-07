import {
  AreaSeries, ColorType, HistogramSeries, LineSeries, LineStyle, LineType, TickMarkType, createTextWatermark,
  type ChartOptions, type DeepPartial, type IChartApi, type ISeriesApi, type ISeriesPrimitive,
  type SeriesType, type Time,
} from 'lightweight-charts';
import { isCalendar, type Bar, type Interval } from '@/lib/market';
import type { Fill, Layer, Trace } from '@/lib/research/studies';
import { chartTime, futureTimes, lowerBound } from './chart-data';

export const chartBackground = '#131722';
const plotLineStyle = { solid: LineStyle.Solid, dashed: LineStyle.Dashed, dotted: LineStyle.Dotted };
export const chartTheme = {
  layout: {
    background: { type: ColorType.Solid, color: chartBackground },
    textColor: '#d1d4dc',
    fontSize: 12,
  },
  grid: { vertLines: { color: '#1e222d' }, horzLines: { color: '#1e222d' } },
  rightPriceScale: { borderColor: '#2a2e39' },
  timeScale: { borderColor: '#2a2e39' },
} satisfies DeepPartial<ChartOptions>;

export function chartOptions(interval: Interval, timeZone: string): DeepPartial<ChartOptions> {
  const calendar = isCalendar(interval);
  const time = new Intl.DateTimeFormat('en-US', {
    timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    ...(interval === '2s' ? { second: '2-digit' } : {}),
  });
  const date = new Intl.DateTimeFormat('en-US', { timeZone, month: 'short', day: 'numeric' });
  const full = new Intl.DateTimeFormat('en-US', {
    timeZone, year: 'numeric', month: 'short', day: 'numeric',
    ...(!calendar ? { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } : {}),
    ...(interval === '2s' ? { second: '2-digit' } : {}),
  });
  return {
    ...chartTheme,
    autoSize: true,
    handleScroll: { vertTouchDrag: false },
    localization: {
      timeFormatter: (value: Time) => typeof value === 'number' ? full.format(value * 1000) : String(value),
    },
    timeScale: {
      ...chartTheme.timeScale,
      timeVisible: !calendar,
      secondsVisible: interval === '2s',
      rightOffset: 2,
      minBarSpacing: 0.1,

      lockVisibleTimeRangeOnResize: true,
      tickMarkFormatter: (value: Time, kind: TickMarkType) => {
        if (typeof value !== 'number' || kind === TickMarkType.Year) return null;
        return (calendar || kind < TickMarkType.Time ? date : time).format(value * 1000);
      },
    },
  };
}

function priceFormat(layer: Layer) {
  if (layer.format === 'volume') return { type: 'volume' as const };
  const precision = layer.precision ?? (layer.format === 'percent' ? 2 : undefined);
  if (precision === undefined) return undefined;
  const minMove = 1 / 10 ** precision;
  return layer.format === 'percent'
    ? { type: 'percent' as const, precision, minMove }
    : { type: 'price' as const, precision, minMove };
}

/** Chart points for one plot. The library colors a line segment by the point it starts from. */
function tracePoints(trace: Trace, times: number[]) {
  const values = trace.future ? [...trace.values, ...trace.future.values] : trace.values;
  const colors = trace.colors && [...trace.colors, ...(trace.future?.colors ?? [])];
  const joined = trace.type === 'line' || trace.type === 'stepline' || trace.type === 'area';
  let next: number | undefined;
  const points: { time: Time; value?: number; color?: string }[] = [];
  for (let i = times.length - 1; i >= 0; i--) {
    const time = chartTime(times[i]);
    if (!Number.isFinite(values[i])) {
      points.push({ time });
      continue;
    }
    const from = joined ? next ?? i : i;
    const color = joined && trace.breaks?.[i] ? 'transparent' : colors ? colors[from] || 'transparent' : undefined;
    points.push({ time, value: values[i], ...(color && { color }) });
    next = i;
  }
  return points.reverse();
}

function addTrace(chart: IChartApi, layer: Layer, trace: Trace, times: number[], pane: number) {
  const bounds = layer.bounds;
  const format = priceFormat(layer);
  const common = {
    color: trace.color,
    priceLineVisible: false,
    lastValueVisible: !!trace.priceLabel,
    ...(trace.priceLabel && { title: trace.label }),
    ...(format && { priceFormat: format }),
    ...(bounds && { autoscaleInfoProvider: () => ({ priceRange: { minValue: bounds[0], maxValue: bounds[1] } }) }),
  };
  const line = {
    ...common,
    lineWidth: trace.width ?? 1,
    crosshairMarkerVisible: false,
    ...(trace.dash && { lineStyle: plotLineStyle[trace.dash] }),
  };
  const points = tracePoints(trace, times);
  if (trace.type === 'histogram' || trace.type === 'columns') {
    const series = chart.addSeries(HistogramSeries, { ...common, base: trace.histogramBase ?? 0 }, pane);
    series.setData(points);
    return series;
  }
  if (trace.type === 'area') {
    const series = chart.addSeries(AreaSeries, {
      ...line, lineColor: trace.color, topColor: trace.color.slice(0, 7) + '55', bottomColor: trace.color.slice(0, 7) + '08',
    }, pane);
    series.setData(points.map(({ time, value }) => ({ time, value })));
    return series;
  }
  const series = chart.addSeries(LineSeries, {
    ...line,
    ...(trace.type === 'stepline' && { lineType: LineType.WithSteps }),
    ...(trace.type === 'circles' && {
      lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 1 + (trace.width ?? 1),
    }),
  }, pane);
  series.setData(points);
  return series;
}

/** Shades the area between two plots, drawn in the coordinates of a series in the same pane. */
function fillPrimitive(
  chart: IChartApi, series: ISeriesApi<SeriesType>, fills: Fill[], times: number[], count: number,
): ISeriesPrimitive {
  const scale = chart.timeScale();
  const view: NonNullable<ReturnType<NonNullable<ISeriesPrimitive['paneViews']>>>[number] = {
    zOrder: () => 'bottom',
    renderer: () => ({
      draw(target) {
        target.useMediaCoordinateSpace(({ context: ctx }) => {
          const range = scale.getVisibleRange();
          if (typeof range?.from !== 'number' || typeof range.to !== 'number') return;
          const first = Math.max(0, lowerBound(times, range.from * 1000) - 1);
          const last = Math.min(times.length, lowerBound(times, range.to * 1000 + 1) + 1);
          for (const fill of fills) {
            const upper = (i: number) => (i < count ? fill.upper[i] : fill.future?.upper[i - count] ?? NaN);
            const lower = (i: number) => (i < count ? fill.lower[i] : fill.future?.lower[i - count] ?? NaN);
            const valid = (i: number) => Number.isFinite(upper(i)) && Number.isFinite(lower(i));
            let previous = -1;
            // A filled gap may start well before the visible range.
            let start = first;
            if (fill.fillGaps) while (start > 0 && !valid(start)) start--;
            for (let i = start; i < last; i++) {
              if (!valid(i)) continue;
              const from = previous;
              previous = i;
              if (from < 0 || (!fill.fillGaps && from !== i - 1)) continue;
              const color = fill.colors ? fill.colors[Math.min(i, count - 1)] : fill.color;
              if (!color) continue;
              const x1 = scale.timeToCoordinate(chartTime(times[from]));
              const x2 = scale.timeToCoordinate(chartTime(times[i]));
              const y = [upper(from), upper(i), lower(i), lower(from)].map((v) => series.priceToCoordinate(v));
              if (x1 === null || x2 === null || y.some((v) => v === null)) continue;
              ctx.fillStyle = color;
              ctx.beginPath();
              ctx.moveTo(x1, y[0]!);
              ctx.lineTo(x2, y[1]!);
              ctx.lineTo(x2, y[2]!);
              ctx.lineTo(x1, y[3]!);
              ctx.closePath();
              ctx.fill();
            }
          }
        });
      },
    }),
  };
  return { paneViews: () => [view] };
}

const plotted = (trace: Trace) => !trace.hidden &&
  (trace.values.some(Number.isFinite) || !!trace.future?.values.some(Number.isFinite));

export function addStudies(
  chart: IChartApi,
  priceSeries: ISeriesApi<'Candlestick'> | ISeriesApi<'Line'>,
  bars: Bar[],
  interval: Interval,
  layers: Layer[],
) {
  const series: ISeriesApi<SeriesType>[] = [];
  const primitives: [ISeriesApi<SeriesType>, ISeriesPrimitive][] = [];
  const priceLines: [ISeriesApi<SeriesType>, ReturnType<typeof priceSeries.createPriceLine>][] = [];
  const watermarks: ReturnType<typeof createTextWatermark<Time>>[] = [];
  const barTimes = bars.map((bar) => bar.t);
  let paneIndex = 0;
  for (const layer of layers) {
    const traces = layer.traces.filter(plotted);
    if (!layer.overlay && traces.length) paneIndex += 1;
    else if (!layer.overlay) continue;
    const pane = layer.overlay ? 0 : paneIndex;
    const ahead = Math.max(0, ...traces.map((trace) => trace.future?.values.length ?? 0));
    const times = [...barTimes, ...futureTimes(bars, interval, ahead)];
    const own = traces.map((trace) => addTrace(chart, layer, trace, times.slice(0, bars.length + (trace.future?.values.length ?? 0)), pane));
    series.push(...own);
    const anchor: ISeriesApi<SeriesType> = layer.overlay ? priceSeries : own[0];
    if (layer.fills?.length) {
      const primitive = fillPrimitive(chart, anchor, layer.fills, times, bars.length);
      anchor.attachPrimitive(primitive);
      primitives.push([anchor, primitive]);
    }
    if (pane > 0) {
      watermarks.push(createTextWatermark(chart.panes()[pane], {
        horzAlign: 'left', vertAlign: 'top',
        lines: [{ text: layer.label, color: '#d1d4dc', fontSize: 11, fontFamily: 'system-ui, sans-serif' }],
      }));
    }
    for (const level of layer.levels ?? []) {
      priceLines.push([anchor, anchor.createPriceLine({
        price: level.price, color: level.color, title: level.label,
        lineStyle: plotLineStyle[level.dash], lineWidth: level.width ?? 1, axisLabelVisible: !!level.priceLabel,
      })]);
    }
  }
  for (const [index, pane] of chart.panes().entries()) pane.setStretchFactor(index === 0 ? 5 : 1);

  return () => {
    for (const label of watermarks) label.detach();
    for (const [owner, line] of priceLines) owner.removePriceLine(line);
    for (const [owner, primitive] of primitives) owner.detachPrimitive(primitive);
    for (const plot of series) chart.removeSeries(plot);
  };
}
