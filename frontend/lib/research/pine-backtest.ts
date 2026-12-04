import type { Bar } from '../market.ts';
import type { Marker, Series } from './studies.ts';

export type Order = { type: 'entry' | 'close'; id?: string; side?: 1 | -1; condition: Series };
export type Fill = { t: number; price: number };
export type BacktestTrade = { entry: Fill; exit: Fill; side: 1 | -1; pnl: number };
export type Backtest = {
  trades: BacktestTrade[];
  markers: Marker[];
  open: { entry: Fill; side: 1 | -1 } | null;
  pending: number;
  skipped: number;
};

export function simulate(
  bars: Bar[],
  orders: Order[],
  onClose: boolean,
  maxGap: number | undefined,
): Backtest {
  let position: { id: string; entry: Fill; side: 1 | -1 } | null = null;
  const trades: BacktestTrade[] = [],
    markers: Marker[] = [];
  let pending: Order[] = [],
    skipped = 0;
  function fill(commands: Order[], t: number, price: number) {
    for (const order of commands) {
      if (
        order.type === 'close' &&
        (!position || (order.id !== undefined && position.id !== order.id))
      )
        continue;
      if (order.type === 'entry' && position?.side === order.side) continue;
      if (position) {
        trades.push({
          entry: position.entry,
          exit: { t, price },
          side: position.side,
          pnl: (price - position.entry.price) * position.side,
        });
        markers.push({ t, kind: 'exit', label: `Exit ${position.id} at ${price.toFixed(2)}` });
        position = null;
      }
      if (order.type === 'entry' && order.side && order.id !== undefined) {
        position = { id: order.id, entry: { t, price }, side: order.side };
        markers.push({
          t,
          kind: order.side === 1 ? 'buy' : 'sell',
          label: `${order.side === 1 ? 'Buy' : 'Short'} ${order.id} at ${price.toFixed(2)}`,
        });
      }
    }
  }
  for (const [i, b] of bars.entries()) {
    if (b.partial || (maxGap !== undefined && i > 0 && b.t - bars[i - 1].t > maxGap)) {
      skipped += pending.length;
      pending = [];
    }
    if (b.partial) continue;
    fill(pending, b.t, b.open);
    pending = orders.filter((o) => {
      const condition = o.condition[i];
      return (
        Number.isFinite(condition) &&
        condition !== 0 &&
        (o.type === 'entry'
          ? position?.side !== o.side
          : !!position && (o.id === undefined || position.id === o.id))
      );
    });
    if (onClose) {
      fill(pending, b.t, b.close);
      pending = [];
    }
  }
  return { trades, markers, open: position, pending: pending.length, skipped };
}

export function markToMarket(bars: Bar[], report: Backtest) {
  const first = bars.find((bar) => !bar.partial);
  if (!first) return [];
  let closed = 0;
  let realized = 0;
  return bars.filter((bar) => !bar.partial).map((bar) => {
    while (closed < report.trades.length && report.trades[closed].exit.t <= bar.t) {
      realized += report.trades[closed].pnl;
      closed++;
    }
    const position = report.trades[closed] ?? report.open;
    const unrealized = position && position.entry.t <= bar.t
      ? position.side * (bar.close - position.entry.price)
      : 0;
    return { t: bar.t, strategy: realized + unrealized, benchmark: bar.close - first.open };
  });
}
