import type { Example } from './rules.ts';

export function nextWeekday(date: string) {
  const day = new Date(date + 'T12:00:00Z');
  do {
    day.setUTCDate(day.getUTCDate() + 1);
  } while (day.getUTCDay() === 0 || day.getUTCDay() === 6);
  return day.toISOString().slice(0, 10);
}
export function testDates(start: string, count: number) {
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(start) ||
    !Number.isFinite(Date.parse(start)) ||
    ![1, 3, 5, 10, 20].includes(count)
  )
    return [];
  const dates = [start];
  while (dates.length < count) dates.push(nextWeekday(dates[dates.length - 1]));
  return dates;
}
export type DayResult = {
  date: string;
  examples: Example[];
  coverage: string;
  warnings: string[];
  error?: string;
};
export function summarize(days: DayResult[], minimum: number) {
  const examples = days.flatMap((d) => d.examples);
  const eligible = examples.flatMap((e) => (e.baseline === undefined ? [] : [e.baseline]));
  const trades = days.flatMap((d) =>
    d.examples.flatMap((e) =>
      e.trade && e.net !== undefined ? [{ date: d.date, t: e.t, ...e.trade, net: e.net }] : [],
    ),
  );
  const mean = (values: number[]) =>
    values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const net = mean(trades.map((t) => t.net)),
    baseline = mean(eligible);
  const difference = net !== null && baseline !== null ? net - baseline : null;
  const incomplete = days.some(
    (d) =>
      d.error || d.coverage !== 'COMPLETE' || !d.examples.some((e) => e.baseline !== undefined),
  );
  const verdict = incomplete
    ? 'Incomplete test window'
    : trades.length < minimum
      ? 'Too few trades'
      : net !== null && net > 0 && difference !== null && difference > 0
        ? 'Met the comparison criteria'
        : 'Below the comparison criteria';
  const counts = { history: 0, price: 0, volume: 0, confirmation: 0, match: 0 };
  for (const example of examples)
    counts[
      example.cause ??
        (example.state === 'Passed' ? 'match' : example.state === 'Failed' ? 'price' : 'history')
    ]++;
  return {
    trades,
    eligible: eligible.length,
    counts,
    candles: examples.length,
    missing: Math.max(0, minimum - trades.length),
    incomplete,
    completeDays: days.filter(
      (d) =>
        !d.error && d.coverage === 'COMPLETE' && d.examples.some((e) => e.baseline !== undefined),
    ).length,
    net,
    baseline,
    difference,
    wins: trades.filter((t) => t.net > 0).length,
    averageWin: mean(trades.filter((t) => t.net > 0).map((t) => t.net)),
    averageLoss: mean(trades.filter((t) => t.net < 0).map((t) => t.net)),
    exits: {
      stop: trades.filter((t) => t.exitReason === 'Stop loss').length,
      target: trades.filter((t) => t.exitReason === 'Profit target').length,
      time: trades.filter((t) => t.exitReason === 'Bar close').length,
    },
    verdict,
  };
}
