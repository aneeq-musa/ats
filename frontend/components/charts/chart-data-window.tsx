import { isCalendar, price, type Bar, type Interval } from '@/lib/market';
import type { Layer } from '@/lib/research/studies';
import { downTrend, upTrend } from './chart-data';
import styles from './market-chart.module.css';

type Row = { label: string; value: string; color?: string };

export default function ChartDataWindow({
  bar, index, layers, interval, timeZone, oldestStored, oldestLoaded, coverageStart,
}: {
  bar: Bar;
  index: number;
  layers: Layer[];
  interval: Interval;
  timeZone: string;
  oldestStored?: number;
  oldestLoaded: number;
  coverageStart?: number;
}) {
  const date = new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    ...(interval === '2s' ? { timeStyle: 'medium' } :
      isCalendar(interval) ? {} : { timeStyle: 'short' }),
    timeZone,
  });
  const overlays: Row[] = layers.flatMap((layer) => [
    ...layer.traces.flatMap((trace) => Number.isFinite(trace.values[index]) ? [{
      label: layer.traces.length === 1 && layer.id !== 'pine' ? layer.label : trace.label,
      value: price(trace.values[index]),
      color: layer.zone ? (layer.zone[index]?.direction === 1 ? upTrend : downTrend) : trace.colors?.[index] ?? trace.color,
    }] : []),
    ...(layer.levels ?? []).map((level) => ({ label: level.label, value: price(level.price), color: level.color })),
  ]);
  const groups: [string, Row[]][] = [
    ['Context', [
      { label: 'Time', value: date.format(bar.t) },
      ...(bar.endT && bar.endT !== bar.t ? [{ label: 'Through', value: date.format(bar.endT) }] : []),
      { label: 'Oldest loaded', value: date.format(oldestLoaded) },
      ...(oldestStored === undefined ? [] : [{ label: 'Oldest stored', value: date.format(oldestStored) }]),
      ...(coverageStart === undefined || oldestStored !== undefined ? [] : [{ label: 'Earliest complete SIP coverage', value: date.format(coverageStart) }]),
    ]],
    ['Price', [
      { label: 'Open', value: price(bar.open) }, { label: 'High', value: price(bar.high) },
      { label: 'Low', value: price(bar.low) }, { label: 'Close', value: price(bar.close) },
    ]],
    ['Activity', [
      { label: 'Volume', value: bar.volume.toLocaleString('en-US') },
      ...(bar.partial ? [{ label: 'Coverage', value: 'Partial candle' }] : []),
    ]],
    ...(overlays.length ? [['Indicators and layers', overlays] satisfies [string, Row[]]] : []),
  ];
  return (
    <details open className={styles.dataWindow}>
      <summary>Data Window</summary>
      <div className={styles.dataGroups}>
        {groups.map(([name, rows]) => (
          <div key={name}>
            <h3>{name}</h3>
            <dl>{rows.map(({ label, value, color }, index) => (
              <div key={label + index}>
                <dt style={{ borderColor: color }}>{label}</dt><dd>{value}</dd>
              </div>
            ))}</dl>
          </div>
        ))}
      </div>
    </details>
  );
}
