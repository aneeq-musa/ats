"""Trading windows and provider bars across the December 2026 cutover."""
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from atsdata.providers.alpaca import AlpacaBars
from atsdata.providers.calendar import ExchangeCalendar
from atsdata.planner.windows import trading_windows


def test_session_boundaries_and_cutover():
    tz=ZoneInfo('America/New_York'); cal=ExchangeCalendar().for_exchange('XNAS')
    before=cal.intraday_sessions(date(2026,12,4),date(2026,12,4))
    assert [(x.start.astimezone(tz).hour,x.end.astimezone(tz).hour) for x in before]==[(4,9),(9,16),(16,20)]
    after=cal.intraday_sessions(date(2026,12,7),date(2026,12,7))
    assert after[0].start.astimezone(tz)==datetime(2026,12,6,21,tzinfo=tz)
    assert after[0].end.astimezone(tz)==datetime(2026,12,7,4,tzinfo=tz)
    assert not cal.intraday_sessions(date(2026,12,25),date(2026,12,25))
    early=cal.intraday_sessions(date(2026,11,27),date(2026,11,27))
    assert early[-1].end.astimezone(tz).hour==17
    spring=cal.intraday_sessions(date(2026,3,9),date(2026,3,9))
    autumn=cal.intraday_sessions(date(2026,11,2),date(2026,11,2))
    assert spring[0].start.astimezone(UTC).hour==8
    assert autumn[0].start.astimezone(UTC).hour==9
    windows=trading_windows(cal,datetime(2026,12,7,1,tzinfo=UTC),datetime(2026,12,7,3,tzinfo=UTC),'1m')
    assert len(windows)==1 and windows[0].start==datetime(2026,12,7,2,tzinfo=UTC)


def test_adapter_retains_extended_and_excludes_pause():
    cal=ExchangeCalendar().for_exchange('XNAS')
    def transport(*args,**kwargs):
        def bar(t): return dict(t=t,o=100,h=101,l=99,c=100,v=10,n=1)
        return {'bars':{'AAPL':[bar('2026-12-06T23:00:00Z'),bar('2026-12-07T01:30:00Z'),bar('2026-12-07T02:00:00Z')]}}
    adapter=AlpacaBars(transport,cal,{'min_delay_minutes':15,'max_bars_per_page':10000})
    adapter.feed='IEX'
    bars=adapter.fetch_bars('AAPL','id','1m',datetime(2026,12,6,22,tzinfo=UTC),datetime(2026,12,7,3,tzinfo=UTC))
    assert [b.session for b in bars]==['OVERNIGHT']
    assert all(b.ts != datetime(2026,12,7,1,30,tzinfo=UTC) for b in bars)


def test_adapter_retains_premarket_and_after_hours():
    cal=ExchangeCalendar().for_exchange('XNAS')
    def transport(*args,**kwargs):
        def bar(t): return dict(t=t,o=100,h=101,l=99,c=100,v=10,n=1)
        return {'bars':{'AAPL':[bar('2026-12-04T13:00:00Z'),bar('2026-12-04T14:30:00Z'),bar('2026-12-04T21:00:00Z'),bar('2026-12-05T01:00:00Z')]}}
    adapter=AlpacaBars(transport,cal,{'min_delay_minutes':15,'max_bars_per_page':10000}); adapter.feed='IEX'
    bars=adapter.fetch_bars('AAPL','id','1m',datetime(2026,12,4,12,tzinfo=UTC),datetime(2026,12,5,2,tzinfo=UTC))
    assert [b.session for b in bars]==['PRE','REGULAR','POST']
