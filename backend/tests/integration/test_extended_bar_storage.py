"""Exercise extended-hour fetch and storage without touching the live database."""
from datetime import UTC, datetime, timedelta
import pytest

from atsdata.domain.models import CoverageKey
from atsdata.domain.models import Bar, Feed, TimeRange
from atsdata.providers.router import BarsRouter
from atsdata.workers.extended_backfill import run


def test_extended_bar_requests_are_saved_and_returned(service):
    instrument,_=service.instrument('AAPL')
    class Transport:
        calls=0
        def __call__(self,provider,method,url,params=None,**kwargs):
            self.calls+=1
            ts=params['start']
            return {'bars':{'AAPL':[{'t':ts,'o':100.,'h':101.,'l':99.,'c':100.,'v':10,'n':1}]}}
    transport=Transport()
    service.transport=transport
    service.bars.transport=transport
    key=CoverageKey(instrument_id=instrument['instrument_id'],dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    for start in (datetime(2026,12,4,13,0,tzinfo=UTC), datetime(2026,12,4,21,0,tzinfo=UTC)):
        end=start+timedelta(minutes=1)
        result=service.get_bars(instrument['instrument_id'],'1m',start.isoformat(),end.isoformat(),feed='SIP',provider='alpaca',max_wait_ms=30000)
        assert len(result['data'])==1
        assert service.store.read(key,start,end)[0].ts==start
        assert not service.ledger.missing(key,start,end)


def test_extended_backfill_preserves_existing_core_and_consumes_all_pages(service):
    instrument,_=service.instrument('AAPL'); sid=instrument['instrument_id']
    start=datetime(2024,4,1,12,tzinfo=UTC); end=datetime(2024,4,1,21,tzinfo=UTC)
    core=datetime(2024,4,1,13,30,tzinfo=UTC)
    key=CoverageKey(instrument_id=sid,dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    original=Bar(instrument_id=sid,timeframe='1m',ts=core,session_date=core.date(),open=99,high=99,low=99,close=99,volume=1,feed=Feed.SIP,source='alpaca',available_at=core,event_time=core)
    service.store.write(key,TimeRange(start=core,end=core+timedelta(minutes=1)),[original],'alpaca')
    class Transport:
        calls=0
        def __call__(self,provider,method,url,params=None,**kwargs):
            self.calls+=1
            ts='2024-04-01T12:00:00Z' if not params.get('page_token') else '2024-04-01T20:00:00Z'
            return {'bars':{'AAPL':[{'t':ts,'o':100,'h':100,'l':100,'c':100,'v':1}]},'next_page_token':'next' if not params.get('page_token') else None}
    transport=Transport(); service.bars.transport=transport
    service.bars=BarsRouter({'alpaca':service.bars},service.config)
    result=run(service,{'instrument':sid,'start':start.isoformat(),'end':end.isoformat()})
    assert result['bars']==2 and transport.calls==2
    assert [x.close for x in service.store.read(key,core,core+timedelta(minutes=1))]==[99]
    assert len(service.store.read(key,start,end))==3
    before=transport.calls
    run(service,{'instrument':sid,'start':start.isoformat(),'end':end.isoformat()})
    assert transport.calls==before+2
    assert len(service.store.read(key,start,end))==3


def test_legacy_whole_day_coverage_does_not_hide_extended_hours(service):
    instrument,_=service.instrument('AAPL'); sid=instrument['instrument_id']
    start=datetime(2024,4,1,12,tzinfo=UTC); end=datetime(2024,4,1,21,tzinfo=UTC)
    key=CoverageKey(instrument_id=sid,dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    core=datetime(2024,4,1,13,30,tzinfo=UTC)
    original=Bar(instrument_id=sid,timeframe='1m',ts=core,session_date=core.date(),open=99,high=99,low=99,close=99,volume=1,feed=Feed.SIP,source='alpaca',available_at=core,event_time=core)
    service.store.write(key,TimeRange(start=start,end=end),[original],'alpaca')
    class Transport:
        def __call__(self,provider,method,url,params=None,**kwargs):
            return {'bars':{'AAPL':[{'t':'2024-04-01T12:00:00Z','o':100,'h':100,'l':100,'c':100,'v':1}]}}
    service.bars.transport=Transport(); service.bars=BarsRouter({'alpaca':service.bars},service.config)
    result=run(service,{'instrument':sid,'start':start.isoformat(),'end':end.isoformat()})
    assert result['bars']==1 and len(service.store.read(key,start,end))==2


def test_extended_backfill_failure_before_last_page_commits_nothing(service):
    instrument,_=service.instrument('AAPL'); sid=instrument['instrument_id']
    start=datetime(2024,4,1,12,tzinfo=UTC); end=datetime(2024,4,1,21,tzinfo=UTC)
    class Transport:
        def __call__(self,provider,method,url,params=None,**kwargs):
            if params.get('page_token'): raise RuntimeError('simulated interruption')
            return {'bars':{'AAPL':[{'t':'2024-04-01T12:00:00Z','o':100,'h':100,'l':100,'c':100,'v':1}]},'next_page_token':'next'}
    service.bars.transport=Transport(); service.bars=BarsRouter({'alpaca':service.bars},service.config)
    with pytest.raises(RuntimeError): run(service,{'instrument':sid,'start':start.isoformat(),'end':end.isoformat()})
    key=CoverageKey(instrument_id=sid,dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    assert service.store.read(key,start,end)==[]
    assert service.ledger.missing(key,start,end)
