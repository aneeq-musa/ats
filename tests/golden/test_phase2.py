from datetime import date

from atsdata.workers.runner import handle


def test_01_cold_hydration(service):
    first = service.get_overview("Apple")
    assert first["data"]["reference"]["data"]["status"] == "resolved"
    assert first["data"]["hydration"]["data"]["status"] == "PENDING"
    while job := service.queue.claim("test", [1]):
        handle(service, job)
        service.queue.finish(job["id"])
    bars = service.get_bars("AAPL", "1d", "2023-01-01", "2025-01-01")
    assert bars["meta"]["coverage"]["status"] == "COMPLETE"
    assert len(bars["data"]) > 400


def test_02_read_through_slices(service):
    service.get_bars("AAPL", "1d", "2023-01-01", "2025-01-01", max_wait_ms=30000)
    count = service.transport.calls
    for tf, a, b in [("1d", "2024-01-01", "2024-04-01"), ("1w", "2023-01-01", "2025-01-01")]:
        assert service.get_bars("AAPL", tf, a, b)["data"]
    assert service.transport.calls == count
    first = service.get_bars(
        "AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51", max_wait_ms=30000
    )
    assert len(first["data"]) == 21
    service.get_bars("AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51")
    assert service.transport.calls == count + 1


def test_03_holiday_no_refetch(service):
    out = service.get_bars("AAPL", "1m", "2026-11-26", "2026-11-27", max_wait_ms=30000)
    assert out["data"] == [] and out["meta"]["coverage"]["status"] == "COMPLETE"
    assert service.transport.calls == 0
    b = service.calendar.bounds(date(2026, 11, 27))
    assert (b.end - b.start).total_seconds() == 210 * 60


def test_04_aapl_split(service):
    i, _ = service.instrument("AAPL")
    actions = service.actions.fetch("AAPL", date(2020, 8, 1), date(2020, 9, 15))
    service.records.save(i["instrument_id"], "corp_actions", "alpaca", actions)
    out = service.get_bars(
        "AAPL", "1d", "2020-08-28", "2020-08-29", adjustment="SPLIT", max_wait_ms=30000
    )
    assert abs(out["data"][0]["close"] - 124.8075) < 0.01


def test_06_listing_bounds_and_no_fabrication(service):
    i = service.resolve_instrument("SpaceX")["data"]["instrument"]
    assert i["ticker"] == "SPCX" and i["listing_date"] == "2026-06-12"
    out = service.get_bars("SPCX", "1d", "2020-01-01", "2026-06-12")
    assert not out["data"] and not out["meta"]["coverage"]["missing"]
    assert (
        service.data_status("SPCX")["data"]["listing_note"]
        == "listed 2026-06-12, history starts there"
    )
    assert service.resolve_instrument("not in registry")["data"]["status"] == "not_found"
