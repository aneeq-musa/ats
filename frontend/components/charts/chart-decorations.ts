import type { IChartApi, ISeriesApi, ISeriesPrimitive } from 'lightweight-charts';
import type { Bar, Interval } from '@/lib/market';
import type { Layer, Profile } from '@/lib/research/studies';
import { volumeProfile, type ProfileResult } from '@/lib/research/volume-profile';
import { bear, bull, chartTime, lowerBound, tradeLevels, type ChartBoundary, type ChartPreview, type ChartTrade } from './chart-data';

function drawProfile(
  ctx: CanvasRenderingContext2D, profile: Profile, result: ProfileResult,
  price: ISeriesApi<'Candlestick'> | ISeriesApi<'Line'>, width: number,
) {
  const amount = (row: ProfileResult['rows'][number]) =>
    profile.volume === 'delta' ? Math.abs(row.up - row.down) : row.up + row.down;
  const largest = Math.max(0, ...result.rows.map(amount));
  const room = (width * profile.width) / 100;
  const bar = (from: number, size: number, top: number, height: number) =>
    ctx.fillRect(profile.placement === 'left' ? from : width - from - size, top, size, height);
  if (profile.showRows && largest) {
    for (const [index, row] of result.rows.entries()) {
      const top = price.priceToCoordinate(row.high);
      const bottom = price.priceToCoordinate(row.low);
      if (top === null || bottom === null) continue;
      const height = Math.max(1, bottom - top - 1);
      const inside = index >= result.valueLow && index <= result.valueHigh;
      const up = inside ? profile.colors.valueUp : profile.colors.up;
      const down = inside ? profile.colors.valueDown : profile.colors.down;
      const size = (amount(row) / largest) * room;
      ctx.globalAlpha = inside ? 0.45 : 0.2;
      if (profile.volume === 'updown') {
        const upSize = row.up + row.down ? (size * row.up) / (row.up + row.down) : 0;
        ctx.fillStyle = up;
        bar(0, upSize, top, height);
        ctx.fillStyle = down;
        bar(upSize, size - upSize, top, height);
      } else {
        ctx.fillStyle = profile.volume === 'delta' && row.down > row.up ? down : up;
        bar(0, size, top, height);
      }
    }
  }
  ctx.globalAlpha = 1;
  const rule = (value: number, color: string, dash: number[]) => {
    const y = price.priceToCoordinate(value);
    if (y === null) return;
    ctx.strokeStyle = color;
    ctx.setLineDash(dash);
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  };
  const poc = result.rows[result.poc];
  if (profile.showPoc) rule((poc.low + poc.high) / 2, profile.colors.poc, []);
  if (profile.showValueArea) {
    rule(result.rows[result.valueHigh].high, profile.colors.edge, [4, 4]);
    rule(result.rows[result.valueLow].low, profile.colors.edge, [4, 4]);
  }
  ctx.setLineDash([]);
}

export function decorations({
  chart, price, bars, interval, layers, boundaries, trades, focused, previews, markedTime,
}: {
  chart: IChartApi;
  price: ISeriesApi<'Candlestick'> | ISeriesApi<'Line'>;
  bars: Bar[];
  interval: Interval;
  layers: Layer[];
  boundaries: ChartBoundary[];
  trades: ChartTrade[];
  focused?: ChartTrade;
  previews: ChartPreview[];
  markedTime?: number;
}): ISeriesPrimitive {
  const scale = chart.timeScale();
  const times = bars.map((bar) => bar.t);
  const levels = [
    ...trades.flatMap((trade) => tradeLevels(trade, bars, interval, true)),
    ...(focused ? tradeLevels(focused, bars, interval, false) : []),
    ...previews.flatMap((preview) => {
      const index = lowerBound(times, preview.t);
      if (bars[index]?.t !== preview.t) return [];
      const to = bars[Math.min(index + 10, bars.length - 1)].t;
      return [
        { price: preview.entry, color: '#60a5fa' },
        { price: preview.stop, color: bear },
        { price: preview.target, color: bull },
      ].flatMap((level) => level.price === undefined ? [] : [
        { price: level.price, color: level.color, from: preview.t, to },
      ]);
    }),
  ];
  // Visible-range profiles are recalculated only when the range changes.
  const profiles = layers.flatMap(({ profile }) => profile ? [{
    profile, key: '', result: null as ProfileResult | null,
  }] : []);
  const xAt = (ms: number) => scale.timeToCoordinate(chartTime(ms));

  const view: NonNullable<ReturnType<NonNullable<ISeriesPrimitive['paneViews']>>>[number] = {
    zOrder: () => 'bottom',
    renderer: () => ({
      draw(target) {
        target.useMediaCoordinateSpace(({ context: ctx, mediaSize: { width, height } }) => {
          const range = scale.getVisibleRange();
          if (typeof range?.from !== 'number' || typeof range.to !== 'number') return;
          ctx.save();
          for (const boundary of boundaries) {
            const x = xAt(boundary.t);
            if (x === null || x < 0 || x > width) continue;
            ctx.strokeStyle = boundary.label ? '#60a5fa' : '#2962ff80';
            ctx.setLineDash([4, 5]);
            ctx.beginPath();
            ctx.moveTo(x, 0);
            ctx.lineTo(x, height);
            ctx.stroke();
            if (boundary.label) {
              ctx.fillStyle = '#93c5fd';
              ctx.font = '12px system-ui';
              ctx.fillText(boundary.label, x + 4, height - 8);
            }
          }
          const mark = markedTime === undefined ? null : xAt(markedTime);
          if (mark !== null) {
            ctx.fillStyle = '#60a5fa40';
            ctx.fillRect(mark - 3, 0, 6, height);
          }
          const visible: [number, number] = [
            lowerBound(times, range.from * 1000), lowerBound(times, range.to * 1000 + 1),
          ];
          for (const entry of profiles) {
            const key = entry.profile.range === 'visible' ? visible.join() : 'all';
            if (entry.key !== key) {
              entry.key = key;
              entry.result = volumeProfile(bars, entry.profile, visible);
            }
            if (entry.result) drawProfile(ctx, entry.profile, entry.result, price, width);
          }
          for (const level of levels) {
            if (level.to < range.from * 1000 || level.from > range.to * 1000) continue;
            const x1 = xAt(level.from);
            const x2 = xAt(level.to);
            const y = price.priceToCoordinate(level.price);
            if (x1 === null || y === null) continue;
            ctx.strokeStyle = level.color;
            ctx.setLineDash([7, 5]);
            ctx.beginPath();
            ctx.moveTo(x1, y);
            ctx.lineTo(x2 ?? x1 + 8, y);
            ctx.stroke();
          }
          ctx.restore();
        });
      },
    }),
  };
  return { paneViews: () => [view] };
}
