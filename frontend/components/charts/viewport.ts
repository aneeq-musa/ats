import { lowerBound } from './chart-data.ts';

export const initialVisibleBars = 150;

export type View = { start: number; count: number };
export function fitView(total: number, count: number, start: number): View {
  const size = Math.min(total, Math.max(1, Math.round(count)));
  return { count: size, start: Math.max(0, Math.min(total - size, Math.round(start))) };
}
export function zoomView(total: number, view: View, factor: number, anchor: number) {
  const count = Math.min(
    total,
    Math.max(1, factor < 1 ? Math.floor(view.count * factor) : Math.ceil(view.count * factor)),
  );
  return fitView(total, count, view.start + (view.count - count) * anchor);
}

export type ChartView = View & { anchor?: number };

export function visibleView(bars: readonly { t: number }[], view: ChartView): View {
  const shift = view.anchor === undefined || bars[0]?.t === view.anchor
    ? 0
    : lowerBound(bars, view.anchor, (bar) => bar.t);
  return { start: view.start + shift, count: view.count };
}
