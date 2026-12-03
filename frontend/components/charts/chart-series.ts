import {
  ColorType, HistogramSeries, LineSeries, LineStyle, TickMarkType, createTextWatermark,
  type ChartOptions, type DeepPartial, type IChartApi, type ISeriesApi, type SeriesType, type Time,
} from 'lightweight-charts';
import { isCalendar, type Bar, type Interval } from '@/lib/market';
import type { Layer } from '@/lib/research/studies';
import { chartTime, downTrend, upTrend } from './chart-data';

export const chartBackground = '#131722';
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

export function addStudies(
  chart: IChartApi,
  priceSeries: ISeriesApi<'Candlestick'> | ISeriesApi<'Line'>,
  bars: Bar[],
  layers: Layer[],
) {
  const series: ISeriesApi<SeriesType>[] = [];
  const priceLines: ReturnType<typeof priceSeries.createPriceLine>[] = [];
  const watermarks: ReturnType<typeof createTextWatermark<Time>>[] = [];
  let paneIndex = 0;
  for (const layer of layers) {
    if (!layer.overlay && layer.traces.length) paneIndex += 1;
    const pane = layer.overlay ? 0 : paneIndex;
    const bounds = layer.bounds;
    for (const trace of layer.traces) {
      const options = {
        color: trace.color, priceLineVisible: false, lastValueVisible: false,
        ...(bounds ? { autoscaleInfoProvider: () => ({
          priceRange: { minValue: bounds[0], maxValue: bounds[1] },
        }) } : {}),
      };
      const points = bars.map((bar, index) => {
        const time = chartTime(bar.t);
        const value = trace.values[index];
        if (!Number.isFinite(value)) return { time };
        return layer.zone
          ? { time, value, color: layer.zone[index]?.direction === 1 ? upTrend : downTrend }
          : { time, value, color: trace.colors?.[index] };
      });
      const plot = trace.histogram
        ? chart.addSeries(HistogramSeries, options, pane)
        : chart.addSeries(LineSeries, {
            ...options, lineWidth: 1, crosshairMarkerVisible: false,
            ...(trace.style === 'dots' ? { lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 2 } : {}),
          }, pane);
      if (layer.zone) {
        // Two line series leave a gap where SuperTrend flips between bands.
        plot.setData(points.map((point, index) => layer.zone?.[index]?.direction === 1 ? point : { time: point.time }));
        const down = chart.addSeries(LineSeries, {
          ...options, color: downTrend, lineWidth: 1, crosshairMarkerVisible: false,
        }, pane);
        down.setData(points.map((point, index) => layer.zone?.[index]?.direction === -1 ? point : { time: point.time }));
        series.push(down);
      } else {
        plot.setData(points);
      }
      series.push(plot);
    }
    if (pane > 0 && layer.traces.length) {
      watermarks.push(createTextWatermark(chart.panes()[pane], {
        horzAlign: 'left', vertAlign: 'top',
        lines: [{
          text: layer.label,
          color: '#d1d4dc',
          fontSize: 11,
          fontFamily: 'system-ui, sans-serif',
        }],
      }));
    }
    for (const level of layer.levels ?? []) {
      priceLines.push(priceSeries.createPriceLine({
        price: level.price, color: level.color, title: level.label,
        lineStyle: level.dotted ? LineStyle.Dotted : LineStyle.Dashed,
        lineWidth: 1, axisLabelVisible: false,
      }));
    }
  }
  for (const [index, pane] of chart.panes().entries()) pane.setStretchFactor(index === 0 ? 5 : 1);

  return () => {
    for (const label of watermarks) label.detach();
    for (const plot of series) chart.removeSeries(plot);
    for (const level of priceLines) priceSeries.removePriceLine(level);
  };
}
