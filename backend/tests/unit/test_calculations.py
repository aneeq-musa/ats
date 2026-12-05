from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from atsdata.domain.calculations import subtract
from atsdata.domain.models import TimeRange


@given(st.lists(st.tuples(st.integers(0, 99), st.integers(1, 100)), max_size=20))
def test_gap_partition_invariant(intervals):
    t = datetime(2024, 1, 1, tzinfo=UTC)
    windows = [
        TimeRange(start=t + timedelta(minutes=a), end=t + timedelta(minutes=b))
        for a, b in intervals
        if a < b
    ]
    missing = subtract(TimeRange(start=t, end=t + timedelta(minutes=100)), windows)
    for n in range(100):
        point = t + timedelta(minutes=n, seconds=30)
        assert any(w.start <= point < w.end for w in windows) != any(
            w.start <= point < w.end for w in missing
        )
