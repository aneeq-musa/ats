'use client';

import { intervals, isCalendar, type Session } from '@/lib/market';

export default function ChartTimeControls({
  session, update,
}: {
  session: Session;
  update: (next: Partial<Session>) => void;
}) {
  return (
    <div className="intervals" role="group" aria-label="Timeframe">
      {intervals.map((interval) => (
        <button
          key={interval}
          type="button"
          className={interval === session.interval ? 'on' : ''}
          aria-pressed={interval === session.interval}
          onClick={() => {
            if (interval !== session.interval) update({
              interval,
              from: isCalendar(interval) && isCalendar(session.interval) ? session.from : undefined,
              span: isCalendar(interval) || interval === '2s' ? undefined : session.span,
            });
          }}
        >
          {interval === '1d' ? '1D' : interval === '1w' ? '1W' : interval}
        </button>
      ))}
    </div>
  );
}
