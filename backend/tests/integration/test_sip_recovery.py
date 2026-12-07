from datetime import UTC, datetime

import pytest

from atsdata.domain.models import CoverageKey
from atsdata.providers.router import BarsRouter
from atsdata.stores.postgres.db import connect
from atsdata.workers.sip_recovery import run


def setup_recovery(service,fail=False):
    instrument,_=service.instrument('AAPL'); sid=instrument['instrument_id']
    cursor=datetime(2024,4,1,13,30,tzinfo=UTC)
    with connect() as c:
        c.execute("INSERT INTO sip_recovery_state(instrument_id,checked_through) VALUES(%s,%s) ON CONFLICT(instrument_id) DO UPDATE SET checked_through=excluded.checked_through",(sid,cursor))
    class Transport:
        def __call__(self,provider,method,url,params=None,**kwargs):
            if params.get('page_token'):
                if fail: raise RuntimeError('interrupted')
                return {'bars':{'AAPL':[{'t':'2024-04-01T13:30:00Z','o':101,'h':101,'l':101,'c':101,'v':1}]}}
            return {'bars':{'AAPL':[{'t':'2024-04-01T13:29:00Z','o':100,'h':100,'l':100,'c':100,'v':1}]},'next_page_token':'page-2'}
    service.bars.transport=Transport(); service.bars=BarsRouter({'alpaca':service.bars},service.config)
    return sid,cursor


def test_recovery_advances_only_after_pages_and_save(service):
    sid,cursor=setup_recovery(service)
    result=run(service,sid,now=datetime(2024,4,1,13,48,tzinfo=UTC))
    target=datetime(2024,4,1,13,32,tzinfo=UTC)
    with connect() as c: checked=c.execute('SELECT checked_through FROM sip_recovery_state WHERE instrument_id=%s',(sid,)).fetchone()['checked_through']
    key=CoverageKey(instrument_id=sid,dataset='bars',timeframe='1m',feed='SIP',provider_id='alpaca')
    assert checked==target and result['bars']==2
    assert len(service.store.read(key,datetime(2024,4,1,13,25,tzinfo=UTC),target))==2


def test_recovery_page_failure_does_not_advance_checkpoint(service):
    sid,cursor=setup_recovery(service,fail=True)
    with pytest.raises(RuntimeError): run(service,sid,now=datetime(2024,4,1,13,48,tzinfo=UTC))
    with connect() as c: checked=c.execute('SELECT checked_through FROM sip_recovery_state WHERE instrument_id=%s',(sid,)).fetchone()['checked_through']
    assert checked==cursor
