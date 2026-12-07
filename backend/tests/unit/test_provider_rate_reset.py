from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from atsdata.stores.postgres.control import ProviderControl
from atsdata.service.transport import retry_delay


def test_zero_remaining_uses_provider_reset():
    calls=[]
    class Connection:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def execute(self,sql,params): calls.append((sql,params))
    control=ProviderControl({'providers':{}})
    reset=datetime.now(UTC)+timedelta(seconds=24)
    with patch('atsdata.stores.postgres.control.connect',return_value=Connection()):
        control.observed('alpaca',42,{'X-RateLimit-Remaining':'0','X-RateLimit-Reset':str(reset.timestamp())})
    assert calls[-1][1][0] == reset and calls[-1][1][1]=='alpaca'


def test_retry_after_handles_missing_numeric_and_date():
    assert retry_delay(None,4)==4
    assert retry_delay('15',4)==15
    assert retry_delay('Thu, 01 Jan 1970 00:00:00 GMT',4)==0
