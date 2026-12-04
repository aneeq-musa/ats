'use client';

import { BaselineSeries, LineSeries, LineStyle, createChart, type MouseEventParams, type Time } from 'lightweight-charts';
import { useEffect, useRef, useState } from 'react';
import { zone } from '@/lib/market';
import { chartTime } from './chart-data';
import { chartTheme } from './chart-series';
import styles from './market-chart.module.css';

export type EquityPoint = { t: number; strategy: number; benchmark?: number };

export default function EquityChart({
  points, baseline, unit, benchmarkLabel,
}: {
  points: EquityPoint[];
  baseline: number;
  unit: string;
  benchmarkLabel: string;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [hoverTime, setHoverTime] = useState<number>();
  const current = points.find(({ t }) => chartTime(t) === hoverTime) ?? points.at(-1);
  useEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, { ...chartTheme, autoSize: true });
    const strategy = chart.addSeries(BaselineSeries, {
      baseValue: { type: 'price', price: baseline },
      topLineColor: '#27cc18', topFillColor1: '#27cc1826', topFillColor2: '#27cc1805',
      bottomLineColor: '#ff0000', bottomFillColor1: '#ff000005', bottomFillColor2: '#ff000026',
      lineWidth: 2, priceLineVisible: false,
    });
    strategy.createPriceLine({
      price: baseline, color: '#9ca3af', lineWidth: 1, lineStyle: LineStyle.Dashed, title: 'Baseline',
    });
    const benchmark = chart.addSeries(LineSeries, {
      color: '#f59e0b', lineWidth: 2, lineStyle: LineStyle.Dashed, priceLineVisible: false,
    });
    strategy.setData(points.map((p) => ({ time: chartTime(p.t), value: p.strategy })));
    benchmark.setData(points.flatMap((p) => p.benchmark === undefined ? [] : [{ time: chartTime(p.t), value: p.benchmark }]));
    chart.timeScale().fitContent();
    const hover = ({ time }: MouseEventParams<Time>) => setHoverTime(typeof time === 'number' ? time : undefined);
    chart.subscribeCrosshairMove(hover);
    return () => { chart.unsubscribeCrosshairMove(hover); chart.remove(); };
  }, [points, baseline]);

  return (
    <details open className={styles.equityPanel}>
      <summary>Performance over time {unit && `· ${unit}`}</summary>
      <div className={styles.equityLegend}>
        <span>{current && new Date(current.t).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short', timeZone: zone })}</span>
        <span>● Strategy {current?.strategy.toFixed(2)}</span>
        {current?.benchmark !== undefined && <span>┄ {benchmarkLabel} {current.benchmark.toFixed(2)}</span>}
      </div>
      <div ref={host} className={styles.equityCanvas} role="img" aria-label="Strategy performance and benchmark" />
    </details>
  );
}
