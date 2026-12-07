from datetime import UTC, datetime, timedelta

from atsdata.realtime.delayed_sip import save_bar
from atsdata.stores.postgres.db import connect


def test_delayed_sip_update_upserts_same_bar_and_rejects_older_delivery(service):
    item,_=service.instrument('AAPL'); sid=item['instrument_id']
    received=datetime(2026,12,4,20,tzinfo=UTC)
    raw={'T':'b','S':'AAPL','t':'2026-12-04T19:45:00Z','o':100,'h':100,'l':100,'c':100,'v':10}
    save_bar(sid,raw,received)
    revised={**raw,'T':'u','c':101,'h':101}
    save_bar(sid,revised,received+timedelta(seconds=30))
    save_bar(sid,raw,received-timedelta(seconds=1))
    with connect() as c:
        rows=c.execute("SELECT feed,payload,received_at FROM stream_bars WHERE instrument_id=%s",(sid,)).fetchall()
    assert len(rows)==1 and rows[0]['feed']=='SIP' and rows[0]['payload']['c']==101
    assert rows[0]['received_at']==received+timedelta(seconds=30)
