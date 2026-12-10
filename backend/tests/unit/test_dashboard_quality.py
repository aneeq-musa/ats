"""Read-only data-quality scan: actual missing slots, closed days, and price spikes."""
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from atsdata.workers import quality


def test_scan_missing_slots_and_large_move():
    at = lambda day, hour, minute: datetime(2026, 12, day, hour, minute, tzinfo=UTC)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'bars.parquet')
        rows = [dict(ts=at(4,14,30), open=100., high=100., low=100., close=100., volume=1,
                     source='alpaca', source_kind='HISTORICAL', revision=1, ingested_at=at(4,15,0)),
                dict(ts=at(4,14,33), open=100., high=100., low=100., close=100., volume=1,
                     source='alpaca', source_kind='HISTORICAL', revision=1, ingested_at=at(4,15,0)),
                dict(ts=at(4,14,34), open=120., high=120., low=120., close=120., volume=1,
                     source='alpaca', source_kind='HISTORICAL', revision=1, ingested_at=at(4,15,0))]
        pq.write_table(pa.Table.from_pylist(rows),path)

        class Result:
            def __init__(self, value): self.value=value
            def fetchone(self): return self.value
            def fetchall(self): return self.value
        class Connection:
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def execute(self,sql,args=None):
                if 'FROM instruments' in sql: return Result({'exchange':'XNAS','listing':None})
                if 'FROM data_coverage' in sql: return Result([
                    {'start_at':at(4,14,30),'end_at':at(4,14,35)},
                    {'start_at':at(25,14,30),'end_at':at(25,14,34)}])
                if 'FROM bar_files' in sql: return Result([{'path':path}])
                if 'FROM quarantine' in sql: return Result([])
                if 'FROM stream_bars' in sql: return Result([])
                return Result(None)
        with patch.object(quality,'connect',return_value=Connection()):
            result = quality.scan_stream('test','1m','SIP','alpaca','RAW')
        assert result['gap_total']==1
        assert any(x['bars']==2 and 'No stored bar' in x['reason'] for x in result['gap_items'])
        assert result['quality_total']==1
        assert any('Large close-to-close' in x['reason'] for x in result['quality_items'])


def test_incremental_skips_rescan_when_nothing_touched():
    stored_quality = [
        {'start': '2026-12-01T00:00:00+00:00', 'end': '2026-12-01T00:00:00+00:00', 'minutes': 0, 'bars': 1,
         'reason': 'Rejected bar: now resolved', 'category': 'quality'},
        {'start': '2026-12-02T00:00:00+00:00', 'end': '2026-12-02T00:01:00+00:00', 'minutes': 1, 'bars': 1,
         'reason': 'Large close-to-close move (+10.0%); review corporate actions and source', 'category': 'quality'},
    ]
    stored_gaps = [{'start': '2026-12-03T00:00:00+00:00', 'end': '2026-12-03T00:01:00+00:00',
                     'minutes': 1, 'bars': 1, 'reason': 'No stored bar; review trade activity', 'category': 'gap'}]

    class Result:
        def __init__(self, value): self.value = value
        def fetchone(self): return self.value
        def fetchall(self): return self.value
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute(self, sql, args=None):
            if 'FROM instruments' in sql: return Result({'exchange': 'XNAS', 'listing': None})
            if 'FROM data_coverage' in sql: return Result([{'id': 5, 'start_at': datetime(2026, 12, 1, tzinfo=UTC),
                                                             'end_at': datetime(2026, 12, 1, 1, tzinfo=UTC)}])
            if 'FROM quarantine' in sql: return Result([])  # the previously-flagged bar was resolved
            return Result(None)
    with patch.object(quality, 'connect', return_value=Connection()):
        result = quality.scan_stream_incremental('test', '1m', 'SIP', 'alpaca', 'RAW', 5, stored_quality, stored_gaps)
    assert result['last_coverage_id'] == 5
    assert result['gap_items'] == stored_gaps  # nothing touched: gaps pass through untouched
    reasons = [x['reason'] for x in result['quality_items']]
    assert not any(r.startswith('Rejected bar:') for r in reasons)  # resolved quarantine item dropped
    assert any('Large close-to-close' in r for r in reasons)  # unrelated move item kept


def test_incremental_rescans_only_touched_and_bordering_rows():
    at = lambda day, hour, minute: datetime(2026, 12, day, hour, minute, tzinfo=UTC)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'bars.parquet')
        minutes = [30, 31, 32, 33, 34, 35, 36, 39]  # row1 (30-34) full; row2 (35-39) missing 37,38
        rows = [dict(ts=at(4, 14, m), open=100., high=100., low=100., close=100., volume=1,
                      source='alpaca', source_kind='HISTORICAL', revision=1, ingested_at=at(4, 15, 0))
                for m in minutes]
        pq.write_table(pa.Table.from_pylist(rows), path)

        old_gap_inside = {'start': at(4, 14, 32).isoformat(), 'end': at(4, 14, 33).isoformat(),
                           'minutes': 1, 'bars': 1, 'reason': 'No stored bar; review trade activity', 'category': 'gap'}
        # Realistic stored survivor outside the touched/bordering rows: regular hours (09:35-09:37
        # EST), bars=2 so it safely re-passes collapse_minute_gaps' regular-hours threshold of 1.
        old_gap_outside = {'start': at(3, 14, 35).isoformat(), 'end': at(3, 14, 37).isoformat(),
                            'minutes': 2, 'bars': 2, 'reason': 'No stored bar; review trade activity', 'category': 'gap'}
        old_move_inside = {'start': at(4, 14, 36).isoformat(), 'end': at(4, 14, 37).isoformat(), 'minutes': 1, 'bars': 1,
                            'reason': 'Large close-to-close move (+15.0%); review corporate actions and source', 'category': 'quality'}
        old_move_outside = {'start': at(3, 14, 0).isoformat(), 'end': at(3, 14, 1).isoformat(), 'minutes': 1, 'bars': 1,
                             'reason': 'Large close-to-close move (+15.0%); review corporate actions and source', 'category': 'quality'}
        old_quarantine = {'start': at(3, 0, 0).isoformat(), 'end': at(3, 0, 0).isoformat(), 'minutes': 0, 'bars': 1,
                           'reason': 'Rejected bar: stale', 'category': 'quality'}

        class Result:
            def __init__(self, value): self.value = value
            def fetchone(self): return self.value
            def fetchall(self): return self.value
        class Connection:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def execute(self, sql, args=None):
                if 'FROM instruments' in sql: return Result({'exchange': 'XNAS', 'listing': None})
                if 'FROM data_coverage' in sql: return Result([
                    {'id': 1, 'start_at': at(4, 14, 30), 'end_at': at(4, 14, 35)},
                    {'id': 2, 'start_at': at(4, 14, 35), 'end_at': at(4, 14, 40)}])
                if 'FROM bar_files' in sql: return Result([{'path': path}])
                if 'FROM quarantine' in sql: return Result([{'ts': at(6, 0, 0).isoformat(), 'reason': 'fresh issue'}])
                if 'FROM stream_bars' in sql: return Result([])
                return Result(None)
        with patch.object(quality, 'connect', return_value=Connection()):
            result = quality.scan_stream_incremental(
                'test', '1m', 'SIP', 'alpaca', 'RAW', 1,
                [old_quarantine, old_move_inside, old_move_outside], [old_gap_inside, old_gap_outside])

    assert result['last_coverage_id'] == 2
    gap_starts = {g['start'] for g in result['gap_items']}
    assert old_gap_outside['start'] in gap_starts  # untouched row: kept
    assert old_gap_inside['start'] not in gap_starts  # bordering row was reprocessed: stale item dropped
    assert any(g['bars'] == 2 for g in result['gap_items'])  # the real gap in the touched row (14:37-14:39)

    reasons = [x['reason'] for x in result['quality_items']]
    assert not any('stale' in r for r in reasons)  # old quarantine item always replaced
    assert any('fresh issue' in r for r in reasons)  # freshly queried quarantine item present
    quality_starts = {x['start'] for x in result['quality_items']}
    assert old_move_outside['start'] in quality_starts  # untouched row: kept
    assert old_move_inside['start'] not in quality_starts  # touched row: stale move item dropped, no longer real


def test_single_minute_is_ignored_but_adjacent_fragments_are_combined():
    # All times fall within regular trading hours (9:30-16:00 America/New_York).
    reason='No stored bar; review trade activity'
    def gap(start,end): return {'start':start,'end':end,'minutes':1,'bars':1,'reason':reason}
    one=gap('2026-12-04T14:35:00+00:00','2026-12-04T14:36:00+00:00')  # 09:35-09:36 EST, isolated
    first=gap('2026-12-04T14:40:00+00:00','2026-12-04T14:41:00+00:00')  # 09:40-09:41 EST
    second=gap('2026-12-04T09:41:00-05:00','2026-12-04T09:42:00-05:00')  # 09:41-09:42 EST, adjacent to first
    result=quality.collapse_minute_gaps([second,one,first])
    assert len(result)==1 and result[0]['bars']==2
