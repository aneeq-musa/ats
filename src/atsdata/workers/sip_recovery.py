"""Resume delayed SIP history from a durable, per-instrument checkpoint."""
from datetime import UTC, datetime, timedelta

from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.service.provider_identity import provider_identifier
from atsdata.stores.postgres.db import connect


def run(service, instrument_id, *, now=None):
    instrument,_=service.instrument(instrument_id)
    if not instrument:
        raise ValueError('INSTRUMENT_NOT_FOUND')
    now=now or datetime.now(UTC)
    target=(now-timedelta(minutes=16)).replace(second=0,microsecond=0)
    cal=service.instrument_calendar(instrument)
    sessions=[s for s in cal.sessions((target-timedelta(days=14)).date(),target.date()) if s.end<=target]
    initial=(sessions[-1].end-timedelta(minutes=5)) if sessions else target-timedelta(days=1)
    with connect() as c:
        c.execute("""INSERT INTO sip_recovery_state(instrument_id,checked_through)
          VALUES(%s,%s) ON CONFLICT(instrument_id) DO NOTHING""",(instrument_id,initial))
        cursor=c.execute('SELECT checked_through FROM sip_recovery_state WHERE instrument_id=%s',(instrument_id,)).fetchone()['checked_through']
    key=CoverageKey(instrument_id=instrument_id,dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    router=service.bars.for_feed('SIP','alpaca',True)
    symbol=provider_identifier(service,instrument,'alpaca')
    fetched=0; checked=0; changed=0; empty=0
    while cursor<target:
        start=cursor-timedelta(minutes=5)
        end=min(cursor+timedelta(days=1),target)
        windows=[]
        for w in cal.intraday_sessions(start.date()-timedelta(days=1),end.date()+timedelta(days=1)):
            lo=max(start,w.start); hi=min(end,w.end)
            if lo<hi: windows.append(TimeRange(start=lo,end=hi))
        if windows:
            # The router returns only after all vendor pages have succeeded.
            rows=router.fetch_bars(symbol,instrument_id,'1m',start,end,calendar=cal,provider_symbols={'alpaca':symbol})
            previous={bar.ts:bar for bar in service.store.read(key,start,end)}
            with connect() as c:
                stream={r['ts']:r['payload'] for r in c.execute("""SELECT ts,payload FROM stream_bars
                    WHERE instrument_id=%s AND feed='SIP' AND ts>=%s AND ts<%s""",
                    (instrument_id,start,end)).fetchall()}
            for bar in rows:
                raw=stream.get(bar.ts); old=previous.get(bar.ts)
                if raw:
                    checked+=1
                    if any(raw.get(a)!=getattr(bar,b) for a,b in (('o','open'),('h','high'),('l','low'),('c','close'),('v','volume'))): changed+=1
                elif old:
                    checked+=1
                    if any(getattr(old,k)!=getattr(bar,k) for k in ('open','high','low','close','volume')): changed+=1
            service.store.write(key,TimeRange(start=start,end=end),rows,'alpaca',coverage_windows=windows)
            fetched+=len(rows)
            empty+=sum(not any(w.start<=bar.ts<w.end for bar in rows) for w in windows)
        # Advance only after the full fetched chunk and all coverage windows commit.
        with connect() as c:
            updated=c.execute("""UPDATE sip_recovery_state SET checked_through=%s,updated_at=now()
              WHERE instrument_id=%s AND checked_through=%s RETURNING checked_through""",(end,instrument_id,cursor)).fetchone()
            if not updated: raise RuntimeError('RECOVERY_CHECKPOINT_CHANGED')
        cursor=end
    return {'checked_through':cursor.isoformat(),'bars':fetched,'compared':checked,
            'changed':changed,'unverified_empty_windows':empty}
