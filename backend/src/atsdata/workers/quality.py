"""Scheduled data-quality scan: quarantine/large-move signals and coverage gaps per stream.

Runs once per scheduled trading-session close (see workers.scheduler), not on
demand, so the dashboard never triggers it by loading or expanding a page.
Results are written to quality_checks, one row per
(instrument_id,timeframe,feed,provider_id,adjustment) stream; the dashboard
only ever reads that table.

Scanning is incremental: every write to data_coverage - new growth or a
backfill that re-splits an older range - gets a fresh bigserial id, so
`id > last_coverage_id` finds every range that changed since the stream's
last check, including corrections to old history. Only that touched span (and
the one untouched coverage row bordering it on each side, so raw gap data is
consistent across the boundary) gets rescanned; everything else is kept from
the stored row. Quarantine is cheap to re-read in full each time, so it is
never left stale. scan_stream() still does a full, unbounded scan and is kept
for ad-hoc debugging via direct docker exec.
"""
from bisect import bisect_left, bisect_right
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from math import ceil
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from atsdata.providers.calendar import ExchangeCalendar
from atsdata.stores.postgres.db import connect

NOTE = (
    'Data quality issues are rejected (quarantined) bars and large close-to-close moves — '
    'signals that stored data from Alpaca may itself be wrong, though real moves, splits and '
    'corrections can also trigger them. Coverage gaps are expected minutes or sessions with no '
    'stored bar at all, which just as often mean no trade printed (especially pre-market and '
    'after-hours) as a feed problem. Isolated single missing minutes in regular hours, and spans '
    'of two minutes or less outside regular hours, are not shown. Unattempted windows are not '
    'checked. 1m moves of 10% and daily moves of 20% or more are flagged as quality issues. '
    'Computed incrementally once per scheduled session close — only coverage that changed since '
    'the last check, backfills and corrections to old history included, is rescanned — not on page load.'
)

QUARANTINE_REASON_PREFIX = 'Rejected bar:'
LOOKBACK = timedelta(days=5)  # padding before a touched window, enough to find a prior bar across a weekend or holiday run for move continuity.


def is_regular_hours(ts):
    local = ts.astimezone(ZoneInfo('America/New_York'))
    return dtime(9, 30) <= local.time() < dtime(16, 0)


def collapse_minute_gaps(items):
    """Combine adjacent ledger fragments before ignoring isolated minutes.

    Regular-hours gaps of a single minute are ignored (brief pauses between
    trades). Pre-market and after-hours trading is thin enough that a gap of
    one or two minutes is routinely just no trade printing, not a data
    problem, so those need three or more consecutive missing minutes before
    they are worth a look.
    """
    reason = 'No stored bar; review trade activity'
    other = [x for x in items if x['reason'] != reason]
    gaps = sorted((x for x in items if x['reason'] == reason), key=lambda x: datetime.fromisoformat(x['start']))
    merged = []
    for gap in gaps:
        if merged and datetime.fromisoformat(merged[-1]['end']) == datetime.fromisoformat(gap['start']):
            merged[-1]['end'] = gap['end']
            merged[-1]['bars'] += gap['bars']
            merged[-1]['minutes'] += gap['minutes']
        else:
            merged.append(dict(gap))
    kept = []
    for gap in merged:
        start = datetime.fromisoformat(gap['start'])
        if is_regular_hours(start):
            threshold = 1
        else:
            threshold = 2
            gap['reason'] = 'No stored bar outside regular trading hours; often just no trade printed'
        if gap['bars'] > threshold:
            kept.append(gap)
    return other + kept


def _coverage_rows(c, instrument_id, timeframe, feed, provider_id, adjustment):
    return c.execute("""SELECT id,lower(covered) AS start_at,upper(covered) AS end_at
        FROM data_coverage WHERE instrument_id=%s AND dataset='bars' AND timeframe=%s
        AND feed=%s AND provider_id=%s AND adjustment=%s
        ORDER BY lower(covered)""", (instrument_id, timeframe, feed, provider_id, adjustment)).fetchall()


def _quarantine_items(c, instrument_id, timeframe, feed, provider_id):
    quarantined = c.execute("""SELECT payload->>'ts' AS ts,reason FROM quarantine
        WHERE instrument_id=%s AND dataset='bars' AND provider_id=%s AND resolution IS NULL
        AND payload->>'timeframe'=%s AND payload->>'feed'=%s""",
        (instrument_id, provider_id, timeframe, feed)).fetchall()
    return [{'start': q['ts'], 'end': q['ts'], 'minutes': 0, 'bars': 1,
             'reason': QUARANTINE_REASON_PREFIX + ' ' + q['reason'], 'category': 'quality'}
            for q in quarantined if q['ts']]


def _observations(c, instrument_id, timeframe, feed, provider_id, start, end):
    """Bars seen for this stream in [start,end), from cold storage and the live buffer."""
    files = c.execute("""SELECT path FROM bar_files WHERE instrument_id=%s AND timeframe=%s
        AND feed=%s AND superseded_by IS NULL AND min_ts<%s AND max_ts>=%s""",
        (instrument_id, timeframe, feed, end, start)).fetchall()
    stream = c.execute("""SELECT ts,payload FROM stream_bars WHERE instrument_id=%s AND feed=%s
        AND %s='1m' AND %s='alpaca' AND ts>=%s""", (instrument_id, feed, timeframe, provider_id, start)).fetchall()
    import duckdb
    paths = [r['path'] for r in files]
    observations = []
    if paths:
        with duckdb.connect() as db:
            table = db.execute("""SELECT ts,open,high,low,close,volume FROM (
                SELECT *,row_number() OVER(PARTITION BY ts ORDER BY
                  (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC) AS rn
                FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
                WHERE source=? AND ts>=? AND ts<?) WHERE rn=1 ORDER BY ts""",
                (paths, provider_id, start, end)).to_arrow_table()
            observations = [(x['ts'], x['open'], x['high'], x['low'], x['close'], x['volume']) for x in table.to_pylist()]
    stored_ts = {x[0] for x in observations}
    for row in stream:
        p = row['payload']
        if row['ts'] not in stored_ts and all(p.get(k) is not None for k in ('o', 'h', 'l', 'c', 'v')):
            observations.append((row['ts'], p['o'], p['h'], p['l'], p['c'], p['v']))
    observations.sort(key=lambda x: x[0])
    return observations


def _gap_items(rows, observations, timeframe, cal, listing):
    """Missing-bar items within the given coverage rows only."""
    seen = {x[0] for x in observations}
    ordered_seen = sorted(ts for ts in seen if not ts.second and not ts.microsecond)
    items = []
    if rows:
        first_day = min(row['start_at'] for row in rows).date() - timedelta(days=1)
        last_day = max(row['end_at'] for row in rows).date() + timedelta(days=1)
        sessions = (cal.intraday_sessions(first_day, last_day) if timeframe == '1m'
                    else cal.sessions(first_day, last_day))
        ends = [x.end for x in sessions]
    else:
        sessions, ends = [], []
    for row in rows:
        start, end = row['start_at'], row['end_at']
        index = bisect_right(ends, start)
        while index < len(sessions) and sessions[index].start < end:
            session = sessions[index]
            index += 1
            local_day = session.start.astimezone(ZoneInfo('America/New_York')).date()
            if session.start.astimezone(ZoneInfo('America/New_York')).hour >= 21:
                local_day = session.end.astimezone(ZoneInfo('America/New_York')).date()
            if listing and local_day < listing:
                continue
            first = max(start, session.start)
            last = min(end, session.end)
            if first >= last:
                continue
            if timeframe == '1d':
                if start <= session.start < end and session.start not in seen:
                    items.append({'start': session.start.isoformat(), 'end': session.end.isoformat(),
                                  'minutes': (session.end - session.start).total_seconds() / 60, 'bars': 1,
                                  'reason': 'Daily bar not found', 'category': 'gap'})
                continue
            cursor = first.replace(second=0, microsecond=0)
            if cursor < first:
                cursor += timedelta(minutes=1)
            first_index = bisect_left(ordered_seen, cursor)
            last_index = bisect_left(ordered_seen, last)
            for present in ordered_seen[first_index:last_index]:
                if present > cursor:
                    minutes = int((present - cursor).total_seconds() / 60)
                    items.append({'start': cursor.isoformat(), 'end': present.isoformat(), 'minutes': minutes,
                                  'bars': minutes, 'reason': 'No stored bar; review trade activity', 'category': 'gap'})
                cursor = present + timedelta(minutes=1)
            if cursor < last:
                minutes = ceil((last - cursor).total_seconds() / 60)
                final = cursor + timedelta(minutes=minutes)
                items.append({'start': cursor.isoformat(), 'end': final.isoformat(), 'minutes': minutes,
                              'bars': minutes, 'reason': 'No stored bar; review trade activity', 'category': 'gap'})
    return items


def _move_items(observations, timeframe, real_window_start):
    """Large close-to-close move items, flagged only from real_window_start onward.

    Observations before real_window_start (lookback padding) are walked too,
    purely to give the first in-range bar a real previous close to compare
    against; they never produce an item themselves.
    """
    items = []
    previous = None
    for ts, o, h, l, close, volume in observations:
        if (previous and (timeframe == '1d' or ts - previous[0] == timedelta(minutes=1))
                and previous[1] > 0 and ts >= real_window_start):
            change = close / previous[1] - 1
            threshold = .10 if timeframe == '1m' else .20
            if abs(change) >= threshold:
                items.append({'start': ts.isoformat(),
                              'end': (ts + timedelta(minutes=1)).isoformat() if timeframe == '1m' else ts.isoformat(),
                              'minutes': 1 if timeframe == '1m' else 0, 'bars': 1,
                              'reason': f'Large close-to-close move ({change:+.1%}); review corporate actions and source',
                              'category': 'quality'})
        previous = (ts, close)
    return items


def scan_stream(instrument_id, timeframe, feed, provider_id, adjustment):
    """Full (unpaginated) quality/gap scan for one stream.

    Manual, on-demand rerun of the same scan the nightly quality_scan job
    performs incrementally; kept only for ad-hoc debugging via direct docker
    exec. The dashboard reads pre-computed results from quality_checks instead.
    """
    if timeframe not in ('1m', '1d') or adjustment != 'RAW':
        raise ValueError('Validation is available for native 1m and 1d RAW bars only')
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instrument = c.execute(
            "SELECT record->>'primary_exchange' AS exchange,record->>'listing_date' AS listing "
            "FROM instruments WHERE instrument_id=%s", (instrument_id,)).fetchone()
        if not instrument:
            raise ValueError('Instrument not found')
        rows = _coverage_rows(c, instrument_id, timeframe, feed, provider_id, adjustment)
        quarantine_items = _quarantine_items(c, instrument_id, timeframe, feed, provider_id)
        if rows:
            window_start = min(row['start_at'] for row in rows)
            window_end = max(row['end_at'] for row in rows)
            observations = _observations(c, instrument_id, timeframe, feed, provider_id, window_start, window_end)
        else:
            window_start, observations = datetime.min.replace(tzinfo=UTC), []
    cal = ExchangeCalendar().for_exchange(instrument['exchange'])
    listing = date.fromisoformat(instrument['listing']) if instrument['listing'] else None
    items = quarantine_items + _gap_items(rows, observations, timeframe, cal, listing) + _move_items(observations, timeframe, window_start)
    if timeframe == '1m':
        items = collapse_minute_gaps(items)
    quality_items = sorted((x for x in items if x['category'] == 'quality'), key=lambda x: x['start'], reverse=True)
    gap_items = sorted((x for x in items if x['category'] == 'gap'), key=lambda x: x['start'], reverse=True)
    return {'quality_items': quality_items, 'quality_total': len(quality_items),
            'gap_items': gap_items, 'gap_total': len(gap_items), 'note': NOTE}


def scan_stream_incremental(instrument_id, timeframe, feed, provider_id, adjustment,
                             last_coverage_id, stored_quality_items, stored_gap_items):
    """Rescan only data_coverage rows touched since last_coverage_id, merged into the stored items.

    `last_coverage_id` is a watermark on data_coverage's own bigserial id: any
    write there, new growth or a backfill/correction that re-splits an older
    range, inserts a fresh row id, so `id > last_coverage_id` finds every
    change since the stream's last check, old history included. The one
    untouched coverage row bordering each touched cluster is reprocessed too,
    so gap data is computed consistently (not a stale, already-collapsed
    fragment next to a freshly raw one) right at the boundary.
    """
    if timeframe not in ('1m', '1d') or adjustment != 'RAW':
        raise ValueError('Validation is available for native 1m and 1d RAW bars only')
    with connect() as c:
        c.execute('SET TRANSACTION READ ONLY')
        instrument = c.execute(
            "SELECT record->>'primary_exchange' AS exchange,record->>'listing_date' AS listing "
            "FROM instruments WHERE instrument_id=%s", (instrument_id,)).fetchone()
        if not instrument:
            raise ValueError('Instrument not found')
        rows = _coverage_rows(c, instrument_id, timeframe, feed, provider_id, adjustment)
        max_id = max((r['id'] for r in rows), default=last_coverage_id)
        touched = [r for r in rows if r['id'] > last_coverage_id]
        quarantine_items = _quarantine_items(c, instrument_id, timeframe, feed, provider_id)
        if not touched:
            quality_items = sorted(
                [x for x in stored_quality_items if not x['reason'].startswith(QUARANTINE_REASON_PREFIX)] + quarantine_items,
                key=lambda x: x['start'], reverse=True)
            return {'quality_items': quality_items, 'quality_total': len(quality_items),
                    'gap_items': stored_gap_items, 'gap_total': len(stored_gap_items),
                    'note': NOTE, 'last_coverage_id': max_id}
        touched_ids = {r['id'] for r in touched}
        starts = {r['start_at'] for r in touched}
        ends = {r['end_at'] for r in touched}
        processed = list(touched)
        for r in rows:
            if r['id'] in touched_ids:
                continue
            if r['end_at'] in starts or r['start_at'] in ends:
                processed.append(r)
        processed.sort(key=lambda r: r['start_at'])
        window_start = min(r['start_at'] for r in processed)
        window_end = max(r['end_at'] for r in processed)
        observations = _observations(c, instrument_id, timeframe, feed, provider_id, window_start - LOOKBACK, window_end)
    cal = ExchangeCalendar().for_exchange(instrument['exchange'])
    listing = date.fromisoformat(instrument['listing']) if instrument['listing'] else None
    fresh = _gap_items(processed, observations, timeframe, cal, listing) + _move_items(observations, timeframe, window_start)
    processed_spans = [(r['start_at'], r['end_at']) for r in processed]

    def stale(item):
        start = datetime.fromisoformat(item['start'])
        return any(lo <= start < hi for lo, hi in processed_spans)

    kept_gaps = [x for x in stored_gap_items if not stale(x)]
    kept_moves = [x for x in stored_quality_items
                  if not x['reason'].startswith(QUARANTINE_REASON_PREFIX) and not stale(x)]
    merged_gaps = kept_gaps + [x for x in fresh if x['category'] == 'gap']
    if timeframe == '1m':
        merged_gaps = collapse_minute_gaps(merged_gaps)
    quality_items = kept_moves + [x for x in fresh if x['category'] == 'quality'] + quarantine_items
    quality_items.sort(key=lambda x: x['start'], reverse=True)
    merged_gaps.sort(key=lambda x: x['start'], reverse=True)
    return {'quality_items': quality_items, 'quality_total': len(quality_items),
            'gap_items': merged_gaps, 'gap_total': len(merged_gaps), 'note': NOTE, 'last_coverage_id': max_id}


def active_streams(symbols=None):
    """Every (instrument_id,timeframe,feed,provider_id,adjustment) combo eligible for a scan."""
    with connect() as c:
        rows = c.execute("""SELECT DISTINCT instrument_id,timeframe,feed,provider_id,adjustment
            FROM data_coverage WHERE dataset='bars' AND timeframe IN ('1m','1d') AND adjustment='RAW'""").fetchall()
    if symbols:
        allowed = set(symbols)
        rows = [r for r in rows if r['instrument_id'] in allowed]
    return rows


def run(service, symbols=None):
    for s in active_streams(symbols):
        key = (s['instrument_id'], s['timeframe'], s['feed'], s['provider_id'], s['adjustment'])
        try:
            with connect() as c:
                existing = c.execute("""SELECT quality_items,gap_items,last_coverage_id FROM quality_checks
                    WHERE instrument_id=%s AND timeframe=%s AND feed=%s AND provider_id=%s AND adjustment=%s""",
                    key).fetchone()
            result = scan_stream_incremental(
                *key, existing['last_coverage_id'] if existing else 0,
                existing['quality_items'] if existing else [], existing['gap_items'] if existing else [])
        except Exception:
            continue
        with connect() as c:
            c.execute("""INSERT INTO quality_checks(instrument_id,timeframe,feed,provider_id,adjustment,
                quality_total,gap_total,quality_items,gap_items,note,last_coverage_id,updated_at)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
                ON CONFLICT (instrument_id,timeframe,feed,provider_id,adjustment) DO UPDATE SET
                quality_total=excluded.quality_total,gap_total=excluded.gap_total,
                quality_items=excluded.quality_items,gap_items=excluded.gap_items,
                note=excluded.note,last_coverage_id=excluded.last_coverage_id,updated_at=now()""",
                (*key, result['quality_total'], result['gap_total'], Jsonb(result['quality_items']),
                 Jsonb(result['gap_items']), result['note'], result['last_coverage_id']))
