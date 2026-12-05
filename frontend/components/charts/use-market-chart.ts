import {
  CandlestickSeries, HistogramSeries, LineSeries, createChart, createSeriesMarkers,
  type MouseEventParams, type SeriesMarker, type Time,
} from 'lightweight-charts';
import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { type Bar, type Interval } from '@/lib/market';
import type { Layer, Marker } from '@/lib/research/studies';
import { addStudies, chartOptions } from './chart-series';
import { decorations } from './chart-decorations';
import { initialVisibleBars, visibleView, type ChartView } from './viewport';
import {
  bear, bull, chartTime, chartTimeline, lowerBound, type ChartBoundary, type ChartPreview,
  type ChartTrade, type History,
} from './chart-data';

function createMarketChart(host: HTMLDivElement) {
  // autoSize must be set at creation: enabled later, the library leaves its wrapper at the
  // first pixel size, which clips indicator panes and the expanded chart.
  const chart = createChart(host, { autoSize: true });
  const candles = chart.addSeries(CandlestickSeries, {
    upColor: bull, downColor: bear, wickUpColor: '#fff', wickDownColor: '#fff',
    borderVisible: false,
  });
  const line = chart.addSeries(LineSeries, { color: '#60a5fa', lineWidth: 2 });
  const volume = chart.addSeries(HistogramSeries, {
    priceScaleId: 'volume', priceFormat: { type: 'volume' },
    lastValueVisible: false, priceLineVisible: false,
  });
  volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  return {
    chart, candles, line, volume,
    candleMarkers: createSeriesMarkers(candles),
    lineMarkers: createSeriesMarkers(line),
  };
}

export function useMarketChart({
  bars, interval, timeZone, line, layers, markers, trades, focused, showLevels, previews,
  boundaries, markedTime, history, onVisibleChange, onHover, onSelect, onDrill,
}: {
  bars: Bar[];
  interval: Interval;
  timeZone: string;
  line: boolean;
  layers: Layer[];
  markers: Marker[];
  trades: ChartTrade[];
  focused?: ChartTrade;
  showLevels: boolean;
  previews: ChartPreview[];
  boundaries?: ChartBoundary[];
  markedTime?: number;
  history?: History;
  onVisibleChange?: (view: ChartView) => void;
  onHover?: (bar: Bar | undefined) => void;
  onSelect?: (bar: Bar) => void;
  onDrill?: (bar: Bar) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const engine = useRef<ReturnType<typeof createMarketChart> | null>(null);
  const pinSelection = useRef(false);
  const previousTimes = useRef<number[]>([]);
  const leftEdge = useRef<number | undefined>(undefined);
  const [viewState, setView] = useState<ChartView>(() => ({
    start: Math.max(0, bars.length - initialVisibleBars), count: Math.min(initialVisibleBars, bars.length), anchor: bars[0]?.t,
  }));
  const view = visibleView(bars, viewState);
  const [active, setActive] = useState<number>();
  const timeline = useMemo(() => chartTimeline(bars, interval), [bars, interval]);
  const barTimes = useMemo(() => bars.map((bar) => bar.t), [bars]);
  const replaceVolume = layers.some((layer) => layer.replaces === 'volume');
  const hoveredBar = useEffectEvent((event: MouseEventParams<Time>) => {
    if (pinSelection.current) return;
    const index = typeof event.time === 'number' ? timeline.indexByTime.get(event.time) : undefined;
    const bar = index === undefined ? undefined : bars[index];
    setActive(bar?.t);
    onHover?.(bar);
  });
  const clickedBar = useEffectEvent((event: MouseEventParams<Time>, drill: boolean) => {
    const index = typeof event.time === 'number' ? timeline.indexByTime.get(event.time) : undefined;
    if (index === undefined) return;
    const bar = bars[index];
    pinSelection.current = false;
    setActive(bar.t);
    (drill ? onDrill : onSelect)?.(bar);
  });
  const syncRange = useEffectEvent(() => {
    const scale = engine.current?.chart.timeScale();
    const logical = scale?.getVisibleLogicalRange();
    const previousLeft = leftEdge.current;
    leftEdge.current = logical?.from;
    const range = scale?.getVisibleRange();
    if (typeof range?.from !== 'number' || typeof range.to !== 'number') return;
    const start = lowerBound(barTimes, range.from * 1000);
    const count = lowerBound(barTimes, range.to * 1000 + 1) - start;
    const anchor = bars[0]?.t;
    setView((old) => old.start === start && old.count === count && old.anchor === anchor
      ? old
      : { start, count, anchor });
    onVisibleChange?.({ start, count, anchor });
    if (
      history?.state === 'idle' && start < 20 &&
      previousLeft !== undefined && logical && logical.from < previousLeft - 0.1
    ) history.loadOlder();
  });

  useEffect(() => {
    if (!host.current) return;
    const instance = createMarketChart(host.current);
    engine.current = instance;
    const { chart } = instance;
    let frame = 0;
    const rangeChanged = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => syncRange());
    };
    const hover = (event: MouseEventParams<Time>) => hoveredBar(event);
    const click = (event: MouseEventParams<Time>) => clickedBar(event, false);
    const drill = (event: MouseEventParams<Time>) => clickedBar(event, true);
    chart.subscribeCrosshairMove(hover);
    chart.subscribeClick(click);
    chart.subscribeDblClick(drill);
    chart.timeScale().subscribeVisibleLogicalRangeChange(rangeChanged);
    return () => {
      cancelAnimationFrame(frame);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(rangeChanged);
      chart.unsubscribeDblClick(drill);
      chart.unsubscribeClick(click);
      chart.unsubscribeCrosshairMove(hover);
      engine.current = null;
      previousTimes.current = [];
      leftEdge.current = undefined;
      chart.remove();
    };
  }, []);

  useEffect(() => {
    engine.current?.chart.applyOptions(chartOptions(interval, timeZone));
  }, [interval, timeZone]);

  useEffect(() => {
    if (!engine.current) return;
    const { chart, candles, line: close, volume } = engine.current;
    const scale = chart.timeScale();
    const old = previousTimes.current;
    const range = scale.getVisibleLogicalRange();
    const anchor = old[0];
    const shift = anchor === undefined ? 0 : lowerBound(timeline.times, anchor);
    const color = (bar: Bar) => bar.close >= bar.open ? bull : bear;
    candles.setData(timeline.times.map((time) => {
      const index = timeline.indexByTime.get(time);
      if (index === undefined) return { time };
      const { open, high, low, close, partial } = bars[index];
      return { time, open, high, low, close, ...(partial ? { color: color(bars[index]) + '88', wickColor: '#ffffff88' } : {}) };
    }));
    close.setData(timeline.times.map((time) => {
      const index = timeline.indexByTime.get(time);
      return index === undefined ? { time } : { time, value: bars[index].close };
    }));
    volume.setData(bars.map((bar) => ({
      time: chartTime(bar.t), value: bar.volume, color: color(bar) + '80',
    })));
    previousTimes.current = timeline.times;
    if (!bars.length) return;
    if (range && timeline.times[shift] === anchor) {
      leftEdge.current = range.from + shift;
      scale.setVisibleLogicalRange({ from: range.from + shift, to: range.to + shift });
    } else {
      scale.setVisibleRange({
        from: chartTime(bars[Math.max(0, bars.length - initialVisibleBars)].t), to: chartTime(bars[bars.length - 1].t),
      });
    }
  }, [bars, timeline]);

  useEffect(() => {
    if (!engine.current) return;
    const { chart, candles, line: close, volume } = engine.current;
    candles.applyOptions({ visible: !line });
    close.applyOptions({ visible: line });
    volume.applyOptions({ visible: !replaceVolume });
    chart.priceScale('right').applyOptions({
      scaleMargins: { top: 0.12, bottom: replaceVolume ? 0.08 : 0.2 },
    });
  }, [line, replaceVolume]);

  useEffect(() => {
    const instance = engine.current;
    if (!instance) return;
    const price = line ? instance.line : instance.candles;
    const point = decorations({
      chart: instance.chart, price, bars, interval, layers, trades: showLevels ? trades : [],
      focused, previews, boundaries: boundaries ?? timeline.boundaries, markedTime,
    });
    price.attachPrimitive(point);
    return () => { if (engine.current === instance) price.detachPrimitive(point); };
  }, [line, bars, interval, layers, trades, focused, showLevels, previews, boundaries, timeline, markedTime]);

  useEffect(() => {
    const instance = engine.current;
    if (!instance) return;
    const remove = addStudies(instance.chart, line ? instance.line : instance.candles, bars, interval, layers);
    return () => { if (engine.current === instance) remove(); };
  }, [bars, interval, layers, line]);

  useEffect(() => {
    const mapped: SeriesMarker<Time>[] = [];
    for (const marker of markers) {
      const time = chartTime(marker.t);
      if (!timeline.indexByTime.has(time)) continue;
      mapped.push({
        time, position: marker.kind === 'buy' ? 'belowBar' : 'aboveBar',
        shape: marker.kind === 'buy' ? 'arrowUp' : marker.kind === 'sell' ? 'arrowDown' : 'circle',
        color: marker.kind === 'buy' ? bull : marker.kind === 'sell' ? bear : '#9ca3af',
      });
    }
    for (const [index, trade] of trades.entries()) {
      const entry = chartTime(trade.entry.t);
      const exit = chartTime(trade.exit.t);
      const long = trade.side === 1;
      const text = String(index + 1);
      if (timeline.indexByTime.has(entry)) mapped.push({
        time: entry, position: long ? 'belowBar' : 'aboveBar',
        shape: long ? 'arrowUp' : 'arrowDown', color: long ? bull : bear, text,
      });
      if (timeline.indexByTime.has(exit)) mapped.push({
        time: exit, position: long ? 'aboveBar' : 'belowBar',
        shape: trade.outcome === 'stop' ? 'square' : 'circle',
        color: trade.outcome === 'stop' ? bear : trade.outcome === 'target' ? bull : '#9ca3af', text,
      });
    }
    mapped.sort((a, b) => Number(a.time) - Number(b.time));
    engine.current?.candleMarkers.setMarkers(line ? [] : mapped);
    engine.current?.lineMarkers.setMarkers(line ? mapped : []);
  }, [timeline, markers, trades, line]);

  function navigate(start: number, count: number) {
    const scale = engine.current?.chart.timeScale();
    if (!scale || !bars.length) return;
    const size = Math.min(bars.length, Math.max(1, Math.round(count)));
    const index = Math.max(0, Math.min(bars.length - size, Math.round(start)));
    scale.setVisibleRange({ from: chartTime(bars[index].t), to: chartTime(bars[index + size - 1].t) });
  }

  function locate(time: number, end = time) {
    const index = lowerBound(barTimes, time);
    const last = lowerBound(barTimes, end);
    const padding = Math.max(8, (last - index) * 3);
    navigate(index - padding, last - index + padding * 2 + 1);
  }

  function selectBar(bar: Bar, pin = false) {
    pinSelection.current = pin;
    const instance = engine.current;
    if (instance) instance.chart.setCrosshairPosition(bar.close, chartTime(bar.t), line ? instance.line : instance.candles);
    setActive(bar.t);
  }

  return { host, view, active, setActive, navigate, locate, selectBar, resumeHover: () => { pinSelection.current = false; } };
}
