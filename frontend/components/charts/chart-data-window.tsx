import { useMemo } from 'react';
import { isCalendar, price, volume, type Bar, type Interval } from '@/lib/market';
import type { Layer } from '@/lib/research/studies';
import { volumeProfile } from '@/lib/research/volume-profile';
import styles from './market-chart.module.css';

type Row = { label: string; value: string; color?: string };

function formatted(layer: Layer, value: number) {
  if (layer.format === 'volume') return volume(value);
  if (layer.precision === undefined) return price(value) + (layer.format === 'percent' ? '%' : '');
  return value.toLocaleString('en-US', {
    minimumFractionDigits: layer.precision, maximumFractionDigits: layer.precision,
  }) + (layer.format === 'percent' ? '%' : '');
}

function layerRows(layer: Layer, index: number): Row[] {
  const shown = layer.traces.filter((trace) => !trace.hidden && !trace.guide);
  return [
    ...shown.flatMap((trace) => Number.isFinite(trace.values[index]) ? [{
      label: layer.id === 'pine' || trace.label === layer.label ? trace.label
        : shown.length === 1 ? layer.label : `${layer.label} · ${trace.label}`,
      value: formatted(layer, trace.values[index]),
      color: trace.colors?.[index] || trace.color,
    }] : []),
    ...(layer.levels ?? []).map((level) => ({ label: level.label, value: price(level.price), color: level.color })),
  ];
}

export default function ChartDataWindow({
  docked = false, bar, bars, visible, index, layers, interval, timeZone, oldestStored, oldestLoaded, coverageStart,
}: {
  docked?: boolean;
  bar: Bar;
  bars: Bar[];
  visible: [number, number];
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
  const [from, to] = visible;
  const profileRows = useMemo(() => layers.flatMap((layer): Row[] => {
    const result = layer.profile && volumeProfile(bars, layer.profile, [from, to]);
    if (!layer.profile || !result) return [];
    const poc = result.rows[result.poc];
    return [
      { label: `${layer.label} · Point of control`, value: price((poc.low + poc.high) / 2), color: layer.profile.colors.poc },
      { label: `${layer.label} · Value area high`, value: price(result.rows[result.valueHigh].high), color: layer.profile.colors.edge },
      { label: `${layer.label} · Value area low`, value: price(result.rows[result.valueLow].low), color: layer.profile.colors.edge },
    ];
  }), [bars, layers, from, to]);
  const overlays = [...layers.flatMap((layer) => layerRows(layer, index)), ...profileRows];
  const change = bar.close - bar.open;
  const groups: [string, Row[]][] = [
    ['Candle', [
      { label: 'Open', value: price(bar.open) }, { label: 'High', value: price(bar.high) },
      { label: 'Low', value: price(bar.low) }, { label: 'Close', value: price(bar.close) },
      { label: 'Change', value: (change >= 0 ? '+' : '') + price(change) },
      { label: 'Volume', value: bar.volume.toLocaleString('en-US') },
      ...(bar.partial ? [{ label: 'Coverage', value: 'Partial candle' }] : []),
    ]],
    ...(overlays.length ? [['Indicators and layers', overlays] satisfies [string, Row[]]] : []),
    ['History', [
      { label: 'Oldest loaded', value: date.format(oldestLoaded) },
      ...(oldestStored === undefined ? [] : [{ label: 'Oldest stored', value: date.format(oldestStored) }]),
      ...(coverageStart === undefined || oldestStored !== undefined ? [] : [{ label: 'Earliest complete SIP coverage', value: date.format(coverageStart) }]),
    ]],
  ];
  const time = date.format(bar.t) + (bar.endT && bar.endT !== bar.t ? ' – ' + date.format(bar.endT) : '');
  const body = (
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
  );
  return docked ? (
    <section className={styles.docked}>
      <header>
        <h2>Data window</h2>
        <p>{time}</p>
      </header>
      {body}
    </section>
  ) : (
    <details open className={styles.dataWindow}>
      <summary>Data window · {time}</summary>
      {body}
    </details>
  );
}
