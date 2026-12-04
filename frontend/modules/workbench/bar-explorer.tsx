import { useState } from 'react';
import { ChevronLeft, ChevronRight, Clock3, List } from 'lucide-react';
import { dateLabel, dayKey, isCalendar, timeLabel, trend, price, type Bar, type Session } from '@/lib/market';
export default function BarExplorer({ session: s, bars }: { session: Session; bars: Bar[] }) {
  const [page, setPage] = useState(0);
  const latest = [...bars].reverse().slice(page * 8, page * 8 + 8);
  const start = bars.length ? dayKey(bars[0].t) : s.date;
  const end = bars.length ? dayKey(bars.at(-1)?.endT ?? bars[bars.length - 1].t) : s.date;
  return (
    <section className="card bartable">
      <div className="cardhead">
        <h2>
          <span className="iconbadge">
            <List size={16} />
          </span>
          Bar explorer <span className="count">{bars.length}</span>
        </h2>
        <span className="tabledate">
          <Clock3 size={13} />
          {dateLabel(start)}{start !== end && ` – ${dateLabel(end)}`} · {s.interval}
        </span>
      </div>
      <div className="tablescroll">
        <table>
          <thead>
            <tr>
              {['Time (ET)', 'Open', 'High', 'Low', 'Close', 'Volume', 'Trend'].map((l) => (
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
                <td className={b.close >= b.open ? 'pos' : 'neg'}>{price(b.close)}</td>
                <td>{b.volume.toLocaleString('en-US')}</td>
                <td>{trend(b)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="tablefoot">
        <span>
          {bars.length
            ? page * 8 +
              1 +
              '–' +
              Math.min(bars.length, page * 8 + 8) +
              ' of ' +
              bars.length +
              ' bars · Newest first'
            : 'No bars returned'}
        </span>
        <div>
          <button
            aria-label="Previous bars"
            className="iconicon"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          <button
            aria-label="Next bars"
            className="iconicon"
            disabled={(page + 1) * 8 >= bars.length}
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={15} />
          </button>
        </div>
      </div>
    </section>
  );
}
