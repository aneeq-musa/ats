"""Instrument lookup must not add an unapproved security."""
from atsdata.service.data import DataService


def test_instrument_miss_never_enriches_automatically():
    class Resolver:
        def resolve(self, query, as_of=None):
            return {'status': 'not_found', 'candidates': [], 'instrument': None}

    def should_not_run(query):
        raise AssertionError('Lookup must not create an instrument')

    service = DataService(Resolver(), None, None, None, None, None, None, None, {},
                          enrich=should_not_run)
    instrument, result = service.instrument('UNAPPROVED')
    assert instrument is None
    assert result['status'] == 'not_found'


def test_hydrate_keeps_initial_minute_history_at_2023_cutoff():
    class Resolver:
        def resolve(self, query, as_of=None):
            return {'status':'resolved','instrument':{'instrument_id':'id','ticker':'AAPL',
                'listing_date':'1980-12-12','timezone':'America/New_York'}}
    class Calendar:
        def sessions(self,start,end): return []
    class Queue:
        def __init__(self): self.jobs=[]
        def enqueue(self,kind,priority,key,payload):
            self.jobs.append((kind,payload)); return len(self.jobs)
    queue=Queue()
    service=DataService(Resolver(),Calendar(),None,None,queue,None,None,None,{})
    service.hydrate('id',depth='standard')
    minute=[p for kind,p in queue.jobs if kind=='bars']
    daily=[p for kind,p in queue.jobs if kind=='daily']
    assert minute and all(p['start'] >= '2023-01-03' for p in minute)
    assert daily[0]['start']=='2016-01-04'
