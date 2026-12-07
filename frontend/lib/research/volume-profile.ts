import type { Bar } from '../market.ts';
import type { Profile } from './studies.ts';

export type ProfileRow = { low: number; high: number; up: number; down: number };
export type ProfileResult = {
  rows: ProfileRow[];
  /** Index of the point of control: the row with the most volume. */
  poc: number;
  /** Lowest and highest row indexes inside the value area. */
  valueLow: number;
  valueHigh: number;
};

const maxRows = 1000;

/** Candles the profile covers; `visible` is the index range shown on screen. */
export function profileWindow(profile: Profile, total: number, visible: [number, number]) {
  if (profile.range === 'last') return [Math.max(0, total - profile.lookback), total] as const;
  if (profile.range === 'visible') {
    return [Math.max(0, visible[0]), Math.min(total, visible[1])] as const;
  }
  return [0, total] as const;
}

/**
 * Volume at price estimated from candles: each candle's volume is spread evenly over its
 * high-low range, counted as up volume when it closes at or above its open.
 */
export function volumeProfile(
  bars: Bar[], profile: Profile, visible: [number, number] = [0, bars.length],
): ProfileResult | null {
  const [from, to] = profileWindow(profile, bars.length, visible);
  let low = Infinity, high = -Infinity;
  for (let i = from; i < to; i++) {
    low = Math.min(low, bars[i].low);
    high = Math.max(high, bars[i].high);
  }
  if (!Number.isFinite(low) || !Number.isFinite(high)) return null;
  const span = high - low;
  const count = span === 0 ? 1 : profile.rowSize
    ? Math.min(maxRows, Math.max(1, Math.ceil(span / profile.rowSize - 1e-9)))
    : profile.rows;
  const step = span === 0 ? 0.000001 : profile.rowSize && count < maxRows ? profile.rowSize : span / count;
  const rows: ProfileRow[] = Array.from({ length: count }, (_, i) => ({
    low: low + i * step, high: low + (i + 1) * step, up: 0, down: 0,
  }));
  const rowAt = (price: number) => Math.max(0, Math.min(count - 1, Math.floor((price - low) / step)));
  for (let i = from; i < to; i++) {
    const bar = bars[i];
    const side = bar.close >= bar.open ? 'up' : 'down';
    if (bar.high === bar.low) rows[rowAt(bar.low)][side] += bar.volume;
    else {
      for (let r = rowAt(bar.low); r <= rowAt(bar.high); r++) {
        const overlap = Math.min(bar.high, rows[r].high) - Math.max(bar.low, rows[r].low);
        if (overlap > 0) rows[r][side] += (bar.volume * overlap) / (bar.high - bar.low);
      }
    }
  }
  const volumes = rows.map((row) => row.up + row.down);
  const total = volumes.reduce((a, b) => a + b, 0);
  const largest = Math.max(...volumes);
  const centre = (count - 1) / 2;
  const poc = volumes.reduce(
    (best, v, i) => v === largest && Math.abs(i - centre) < Math.abs(best - centre) ? i : best,
    volumes.indexOf(largest),
  );
  // Grow outward from the point of control, taking the larger neighbouring row each time.
  let valueLow = poc, valueHigh = poc, inside = volumes[poc];
  while (inside < (total * profile.valueArea) / 100 - 1e-9 && (valueLow > 0 || valueHigh < count - 1)) {
    const above = volumes[valueHigh + 1] ?? -1;
    const below = volumes[valueLow - 1] ?? -1;
    const takeAbove = above > below || (above === below && valueHigh + 1 - poc <= poc - (valueLow - 1));
    inside += takeAbove ? volumes[++valueHigh] : volumes[--valueLow];
  }
  return { rows, poc, valueLow, valueHigh };
}
