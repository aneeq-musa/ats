import { dateLabel, dayKey, isCalendar, price, volume, trend, timeLabel, type Interval, type ChartData } from '@/lib/market';

/** The visible window at a glance, as one strip under the instrument header. */
export default function WindowSummary({
  data: d,
  interval,
}: {
  data: ChartData;
  interval: Interval;
}) {
  const { bars } = d,
    first = bars[0],
    last = bars.at(-1);
  const high = Math.max(...bars.map((b) => b.high)),
    low = Math.min(...bars.map((b) => b.low));
  const total = bars.reduce((n, b) => n + b.volume, 0);
  const format = (time: number) => isCalendar(interval)
    ? timeLabel(time, interval)
    : dateLabel(dayKey(time)) + ' · ' + timeLabel(time, interval);
  const position = (n: number) => (high === low ? 50 : ((n - low) / (high - low)) * 100);
  const stat = (n: number) => (last ? price(n) : '—');
  return (
    <section className="summary" aria-label="Window summary">
      <p className="visible-period">
        {last ? `Visible window: ${format(first.t)} – ${format(last.endT ?? last.t)}` : 'Visible window: no bars'}
      </p>
      <dl>
        <div>
          <dt>Open</dt>
          <dd>{stat(first?.open)}</dd>
        </div>
        <div>
          <dt>High</dt>
          <dd>{stat(high)}</dd>
        </div>
        <div>
          <dt>Low</dt>
          <dd>{stat(low)}</dd>
        </div>
        <div className="range">
          <dt>
            Price range{last && <span>{price(high - low)} {d.currency}</span>}
          </dt>
          <dd>
            <div className="rangebar" aria-hidden="true">
              <span className="wick" />
              {last && (
                <i
                  className={last.close < first.open ? 'down' : undefined}
                  style={{
                    left: Math.min(position(first.open), position(last.close)) + '%',
                    width: Math.abs(position(last.close) - position(first.open)) + '%',
                  }}
                />
              )}
            </div>
          </dd>
        </div>
        <div>
          <dt>Volume</dt>
          <dd>{last ? volume(total) : '—'}</dd>
        </div>
        <div>
          <dt>Up / down / flat</dt>
          <dd>
            {['Up', 'Down', 'Flat']
              .map((t) => bars.filter((b) => trend(b) === t).length)
              .join(' / ')}
          </dd>
        </div>
      </dl>
    </section>
  );
}
