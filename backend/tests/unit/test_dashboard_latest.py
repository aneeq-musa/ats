"""Latest dashboard uses saved bars, separate feeds and saved quote timestamps."""
import importlib.util
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

spec = importlib.util.spec_from_file_location('dashboard_latest', str(__import__('pathlib').Path(__file__).resolve().parents[3] / 'ATS-dashboard' / 'discovery_worker.py'))
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


def test_latest_market_keeps_feeds_and_quote_distinct():
    stamp = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    previous = datetime(2026, 12, 3, 14, 30, tzinfo=UTC)
    with tempfile.TemporaryDirectory() as tmp:
        minute = str(Path(tmp) / 'minute.parquet')
        daily = str(Path(tmp) / 'daily.parquet')
        common = dict(source='alpaca', source_kind='HISTORICAL', revision=1, ingested_at=stamp)
        pq.write_table(pa.Table.from_pylist([dict(ts=stamp,close=102.,volume=50,trade_count=3,feed='SIP',**common)]),minute)
        pq.write_table(pa.Table.from_pylist([dict(ts=previous,session_date=date(2026,12,3),close=100.,feed='SIP',**common)]),daily)
        files=[dict(instrument_id='id',timeframe='1m',feed='SIP',path=minute,min_ts=stamp,max_ts=stamp),
               dict(instrument_id='id',timeframe='1d',feed='SIP',path=daily,min_ts=previous,max_ts=previous)]
        class Result:
            def __init__(self, value): self.value=value
            def fetchall(self): return self.value
        class Connection:
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def execute(self,sql,args=None):
                if 'FROM instruments' in sql: return Result([dict(instrument_id='id',ticker='ABC',name='Example')])
                if 'FROM live_quotes' in sql: return Result([dict(instrument_id='id',payload=dict(feed='IEX',bid=101.,ask=102.,ts=stamp.isoformat()),updated_at=stamp)])
                if 'FROM stream_bars' in sql: return Result([])
                if 'FROM bar_files' in sql: return Result(files)
                return Result([])
        with patch.object(worker,'connect',return_value=Connection()): result=worker.latest_market()['rows']
        sip=next(x for x in result if x['feed']=='SIP'); iex=next(x for x in result if x['feed']=='IEX')
        assert sip['bar']['close']==102 and sip['previous_close']['close']==100 and sip['quote'] is None
        assert iex['bar'] is None and iex['quote']['bid']==101 and iex['quote_received']==stamp
