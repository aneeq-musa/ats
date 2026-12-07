"""One bounded SIP chunk; all pages precede an atomic file/coverage commit."""
from datetime import UTC, datetime, timedelta

from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.planner.windows import parse_time
from atsdata.service.provider_identity import provider_identifier


def run(service, payload):
    instrument, _ = service.instrument(payload['instrument'])
    if not instrument:
        raise ValueError('INSTRUMENT_NOT_FOUND')
    start=parse_time(payload['start'],'UTC')
    end=min(parse_time(payload['end'],'UTC'),datetime.now(UTC)-timedelta(minutes=16))
    if end<=start:
        return {'windows':0,'bars':0,'unverified_empty_windows':0}
    cal=service.instrument_calendar(instrument)
    first=start.date()-timedelta(days=1); last=end.date()+timedelta(days=1)
    core={(w.start,w.end) for w in cal.sessions(first,last)}
    key=CoverageKey(instrument_id=instrument['instrument_id'],dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    # Legacy coverage often spans entire months even though only regular hours
    # were requested. It is not evidence of extended-hour coverage; replay the
    # bounded chunk and use the durable job state as the checkpoint instead.
    missing=[]
    for window in cal.intraday_sessions(first,last):
        if (window.start,window.end) in core:
            continue
        lo=max(start,window.start); hi=min(end,window.end)
        if lo<hi:
            missing.append(TimeRange(start=lo,end=hi))
    if not missing:
        return {'windows':0,'bars':0,'unverified_empty_windows':0}
    router=service.bars.for_feed('SIP','alpaca',True)
    symbol=provider_identifier(service,instrument,'alpaca')
    bars=router.fetch_bars(symbol,instrument['instrument_id'],'1m',start,end,
                           calendar=cal,provider_symbols={'alpaca':symbol})
    selected=[bar for bar in bars if any(w.start<=bar.ts<w.end for w in missing)]
    window=TimeRange(start=min(w.start for w in missing),end=max(w.end for w in missing))
    service.store.write(key,window,selected,'alpaca',coverage_windows=missing)
    empty=sum(not any(w.start<=bar.ts<w.end for bar in selected) for w in missing)
    return {'windows':len(missing),'bars':len(selected),'unverified_empty_windows':empty}
