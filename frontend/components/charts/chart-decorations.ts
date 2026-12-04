import type { IChartApi, ISeriesApi, ISeriesPrimitive } from 'lightweight-charts';
import type { Bar, Interval } from '@/lib/market';
import type { Layer } from '@/lib/research/studies';
import { bear, bull, chartTime, lowerBound, tradeLevels, type ChartBoundary, type ChartPreview, type ChartTrade } from './chart-data';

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
  const profiles = layers.flatMap(({ profile }) => profile ? [{
    ...profile, max: Math.max(0, ...profile.bins.map((bin) => bin.volume)),
  }] : []);
  const xAt = (ms: number) => scale.timeToCoordinate(chartTime(ms));

  const view: NonNullable<ReturnType<NonNullable<ISeriesPrimitive['paneViews']>>>[number] = {
    zOrder: () => 'bottom',
    renderer: () => ({
      draw(target) {
        target.useMediaCoordinateSpace(({ context: ctx, mediaSize: { width, height } }) => {
          const range = scale.getVisibleRange();
          if (typeof range?.from !== 'number' || typeof range.to !== 'number') return;
          const start = Math.max(0, lowerBound(times, range.from * 1000) - 1);
          const end = lowerBound(times, range.to * 1000 + 1) + 1;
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
          for (const profile of profiles) {
            if (!profile.max) continue;
            for (const bin of profile.bins) {
              const top = price.priceToCoordinate(bin.high);
              const bottom = price.priceToCoordinate(bin.low);
              if (top === null || bottom === null) continue;
              const size = (bin.volume / profile.max) * Math.min(width * 0.22, 125);
              ctx.fillStyle = profile.color;
              ctx.globalAlpha = bin.volume === profile.max ? 0.36 : 0.17;
              ctx.fillRect(width - size, top, size, Math.max(1, bottom - top - 1));
            }
          }
          ctx.globalAlpha = 1;
          for (const { zone } of layers) {
            if (!zone) continue;
            for (let i = start + 1; i < Math.min(end, zone.length); i++) {
              const left = zone[i - 1];
              const right = zone[i];
              if (!left || !right || left.direction !== right.direction) continue;
              const x1 = xAt(bars[i - 1].t);
              const x2 = xAt(bars[i].t);
              const y1 = price.priceToCoordinate(left.upper);
              const y2 = price.priceToCoordinate(right.upper);
              const y3 = price.priceToCoordinate(right.lower);
              const y4 = price.priceToCoordinate(left.lower);
              if (x1 === null || x2 === null || y1 === null || y2 === null || y3 === null || y4 === null) continue;
              ctx.fillStyle = left.direction === 1 ? '#08998126' : '#f2364526';
              ctx.beginPath();
              ctx.moveTo(x1, y1);
              ctx.lineTo(x2, y2);
              ctx.lineTo(x2, y3);
              ctx.lineTo(x1, y4);
              ctx.closePath();
              ctx.fill();
            }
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
