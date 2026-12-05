import os
from datetime import UTC, datetime

import pytest

from atsdata.providers.ticks import AlpacaTicks
from atsdata.providers.tiingo import TiingoBars
from atsdata.runtime import create_service


def test_tiingo_raw_daily_fixture(service):
    p = TiingoBars(service.transport, service.calendar, service.config["providers"]["tiingo"])
    rows = p.fetch_bars(
        "AAPL", "sid", "1d", datetime(2026, 11, 5, tzinfo=UTC), datetime(2026, 11, 7, tzinfo=UTC)
    )
    assert len(rows) == 2 and rows[0].close == 344.17
    assert all(r.feed == "UNKNOWN" for r in rows)
    assert p.limits()["license_class"] == "PERSONAL"


def test_ticks_contract_and_ttl_eviction(service):
    out = service.get_ticks("AAPL", "trades", "2024-04-01T09:30", "2024-04-01T09:30:01", limit=2)
    assert len(out["data"]) == 2 and out["meta"]["page"]["next"]
    calls = service.transport.calls
    again = service.get_ticks("AAPL", "trades", "2024-04-01T09:30", "2024-04-01T09:30:01", limit=2)
    assert (
        service.transport.calls == calls
        and again["meta"]["provenance"][0]["served_from"] == "STORE"
    )
    from atsdata.stores.postgres.db import connect

    with connect() as c:
        c.execute("UPDATE tick_windows SET expires_at=now()-interval '1 second'")
    service.tick_cache.evict()
    assert not [
        r
        for r in service.ledger.summary(out["meta"]["instrument"]["instrument_id"])
        if r["dataset"] == "ticks_trades"
    ]


@pytest.mark.live
@pytest.mark.parametrize("provider", ["tiingo", "ticks"])
def test_live_second_bars_and_ticks(provider):
    if os.environ.get("ATS_LIVE_TESTS") != "1":
        pytest.skip("explicit live opt-in required")
    s = create_service()
    if provider == "tiingo":
        adapter = TiingoBars(s.transport, s.calendar, s.config["providers"]["tiingo"])
        rows = adapter.fetch_bars(
            "AAPL",
            "contract",
            "1d",
            datetime(2026, 11, 5, tzinfo=UTC),
            datetime(2026, 11, 7, tzinfo=UTC),
        )
        assert rows and all(r.feed == "UNKNOWN" for r in rows)
    else:
        adapter = AlpacaTicks(s.transport)
        for kind in ("trades", "quotes"):
            rows, token = adapter.fetch(
                "AAPL",
                "contract",
                kind,
                datetime(2024, 4, 1, 13, 30, tzinfo=UTC),
                datetime(2024, 4, 1, 13, 30, 1, tzinfo=UTC),
                limit=2,
            )
            assert len(rows) == 2 and token
