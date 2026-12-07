"""Read-only dashboard scan: actual missing slots, closed days, and price spikes."""
import importlib.util
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

spec = importlib.util.spec_from_file_location('discovery_worker', str(__import__('pathlib').Path(__file__).resolve().parents[3] / 'ATS-dashboard' / 'discovery_worker.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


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
        payload=dict(id='test',timeframe='1m',feed='SIP',provider='alpaca',adjustment='RAW',page=0)
        with patch.object(worker,'connect',return_value=Connection()): result=worker.gaps(payload)
        assert result['total']==2
        assert any(x['bars']==2 and 'No stored bar' in x['reason'] for x in result['items'])
        assert any('Large close-to-close' in x['reason'] for x in result['items'])


def test_single_minute_is_ignored_but_adjacent_fragments_are_combined():
    reason='No stored bar; review trade activity'
    def gap(start,end): return {'start':start,'end':end,'minutes':1,'bars':1,'reason':reason}
    one=gap('2026-12-04T13:00:00+00:00','2026-12-04T13:01:00+00:00')
    first=gap('2026-12-04T14:00:00+00:00','2026-12-04T14:01:00+00:00')
    second=gap('2026-12-04T09:01:00-05:00','2026-12-04T09:02:00-05:00')
    result=worker.collapse_minute_gaps([second,one,first])
    assert len(result)==1 and result[0]['bars']==2
