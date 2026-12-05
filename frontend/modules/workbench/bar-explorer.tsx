import { useState } from 'react';
import { ChevronLeft, ChevronRight, Clock3 } from 'lucide-react';
import { dateLabel, dayKey, isCalendar, timeLabel, price, volume, type Bar, type Session } from '@/lib/market';
export default function BarExplorer({ session: s, bars }: { session: Session; bars: Bar[] }) {
  const [page, setPage] = useState(0);
  const size = 10;
  const latest = [...bars].reverse().slice(page * size, page * size + size);
  const peak = Math.max(1, ...latest.map((b) => b.volume));
  const start = bars.length ? dayKey(bars[0].t) : s.date;
  const end = bars.length ? dayKey(bars.at(-1)?.endT ?? bars[bars.length - 1].t) : s.date;
  return (
    <section className="card bartable">
      <div className="cardhead">
        <h2>
          Bar explorer <span className="count">{bars.length}</span>
        </h2>
        <span className="tabledate">
          <Clock3 />
          {dateLabel(start)}{start !== end && ` – ${dateLabel(end)}`} · {s.interval}
        </span>
      </div>
      <div className="tablescroll">
        <table>
          <thead>
            <tr>
              {['Time (ET)', 'Open', 'High', 'Low', 'Close', 'Change', 'Volume'].map((l) => (
                <th key={l}>{l}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {latest.map((b) => (
              <tr key={b.t}>
                <td>
                  {!isCalendar(s.interval) && start !== end && dateLabel(dayKey(b.t)) + ' · '}
                  {timeLabel(b.t, s.interval)}
                  {b.partial && ' *'}
                </td>
                <td>{price(b.open)}</td>
                <td>{price(b.high)}</td>
                <td>{price(b.low)}</td>
                <td>{price(b.close)}</td>
                <td className={b.close > b.open ? 'pos' : b.close < b.open ? 'neg' : undefined}>
                  {b.close > b.open ? '+' : ''}
                  {(((b.close - b.open) / b.open) * 100).toFixed(2)}%
                </td>
                <td className="volcell" title={b.volume.toLocaleString('en-US') + ' shares'}>
                  <i aria-hidden="true" style={{ width: (b.volume / peak) * 56 + 'px' }} />
                  <span>{volume(b.volume)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="tablefoot">
        <span>
          {bars.length
            ? `${page * size + 1}–${Math.min(bars.length, (page + 1) * size)} of ${bars.length} bars · Newest first`
            : 'No bars returned'}
        </span>
        <div>
          <button
            aria-label="Previous bars"
            className="iconicon"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft />
          </button>
          <button
            aria-label="Next bars"
            className="iconicon"
            disabled={(page + 1) * size >= bars.length}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
    </section>
  );
}
