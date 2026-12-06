from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from atsdata.domain.models import TimeRange
from atsdata.planner.holes import minute_holes


def test_only_consecutive_missing_minutes_are_reported():
    start=datetime(2026,12,4,14,30,tzinfo=UTC)
    window=TimeRange(start=start,end=start+timedelta(minutes=7))
    class Calendar:
        def sessions(self,start,end): return [window]
    rows=[SimpleNamespace(ts=start+timedelta(minutes=n)) for n in (0,2,5,6)]
    gaps=minute_holes(Calendar(),window,rows)
    assert len(gaps)==1
    assert gaps[0].start==start+timedelta(minutes=3)
    assert gaps[0].end==start+timedelta(minutes=5)


def test_boundary_single_minute_remains_unverified():
    start=datetime(2026,12,4,14,30,tzinfo=UTC)
    window=TimeRange(start=start,end=start+timedelta(minutes=3))
    class Calendar:
        def sessions(self,start,end): return [window]
    rows=[SimpleNamespace(ts=start+timedelta(minutes=n)) for n in (1,2)]
    gaps=minute_holes(Calendar(),window,rows)
    assert len(gaps)==1 and gaps[0].start==start
