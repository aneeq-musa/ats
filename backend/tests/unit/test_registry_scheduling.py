from datetime import UTC, datetime
from unittest.mock import patch

from atsdata.workers import scheduler


def test_scheduler_uses_approved_instrument_ids():
    scheduled=[]
    class Result:
        def fetchall(self): return [{'instrument_id':'id-1'},{'instrument_id':'id-2'}]
        def fetchone(self): return None
    class Connection:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def execute(self,sql,args=None):
            if 'FROM instruments i' in sql:
                assert "m.identifier_type='ASSET_ID'" in sql
            return Result()
    class Queue:
        def enqueue(self,kind,priority,key,payload):
            scheduled.append((kind,payload))
            return len(scheduled)
    class Calendar:
        def sessions(self,start,end): return []
    class Service:
        queue=Queue()
        calendar=Calendar()
    with patch.object(scheduler,'connect',side_effect=lambda:Connection()):
        scheduler.tick(Service(),datetime(2026,12,4,12,tzinfo=UTC))
    assert scheduled and all(job[1]['symbols']==['id-1','id-2'] for job in scheduled)


def test_reference_refresh_does_not_discover_instruments():
    from atsdata.workers.content import refresh
    calls=[]
    class Service:
        def instrument(self,symbol): return ({'instrument_id':symbol,'ticker':'W'},None)
        def enrich(self,*args,**kwargs): raise AssertionError('scheduled refresh must not discover instruments')
    with patch('atsdata.workers.asset_reference.refresh_asset_reference',side_effect=lambda service,sid:calls.append(sid)):
        refresh(Service(),'refresh_reference',['approved-id'])
    assert calls==['approved-id']
