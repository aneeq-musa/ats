from datetime import date

from atsdata.providers.calendar import ExchangeCalendar


def test_dst_and_early_closes():
    cal = ExchangeCalendar()
    for day, hour in [("2026-03-06", 14), ("2026-03-09", 13), ("2026-11-02", 14)]:
        assert cal.bounds(date.fromisoformat(day)).start.hour == hour
    for day in ["2026-11-27", "2026-12-24"]:
        b = cal.bounds(date.fromisoformat(day))
        assert (b.end - b.start).total_seconds() == 210 * 60
    assert cal.bounds(date(2026, 11, 26)) is None
