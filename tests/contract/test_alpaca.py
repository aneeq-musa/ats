import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atsdata.domain.models import LicenseViolation
from atsdata.providers.alpaca import AlpacaBars
from atsdata.providers.calendar import ExchangeCalendar
from atsdata.stores.postgres.control import ProviderControl


def test_recorded_pagination_inclusive_end_and_regular_session():
    body = json.loads(Path("tests/fixtures/bars_AAPL_2024-04-01_1Min.json").read_text())["body"]
    raw = body["bars"]["AAPL"]
    calls = []

    def transport(*args, params, **kwargs):
        calls.append(dict(params))
        return {
            "bars": {"AAPL": raw[:10] if "page_token" not in params else raw[10:]},
            "next_page_token": "page2" if len(calls) == 1 else None,
        }

    p = AlpacaBars(
        transport, ExchangeCalendar(), {"max_bars_per_page": 10000, "min_delay_minutes": 15}
    )
    start = datetime(2024, 4, 1, 13, 30, tzinfo=UTC)
    end = datetime(2024, 4, 1, 13, 51, tzinfo=UTC)
    rows = p.fetch_bars("AAPL", "sid", "1m", start, end)
    assert len(rows) == 21
    assert all(start <= r.ts < end and r.feed == "SIP" for r in rows)
    assert calls[1]["page_token"] == "page2"
    assert p.limits()["history_start"] == "2016-01-04"


def test_license_gate():
    with pytest.raises(LicenseViolation):
        ProviderControl(
            {"providers": {"a": {"license_class": "PERSONAL", "license_verified_on": None}}}, "prod"
        )


@pytest.mark.live
def test_live_alpaca_contract():
    import os

    if os.environ.get("ATS_LIVE_TESTS") != "1":
        pytest.skip("ATS_LIVE_TESTS=1 opts into real free calls")
    from atsdata.runtime import create_service

    s = create_service()
    rows = s.bars.fetch_bars(
        "AAPL",
        "live-contract",
        "1m",
        datetime(2024, 4, 1, 13, 30, tzinfo=UTC),
        datetime(2024, 4, 1, 13, 51, tzinfo=UTC),
    )
    assert len(rows) == 21
    assert all(r.feed == "SIP" for r in rows)


def test_daily_query_boundary_uses_vendor_midnight(service):
    calls = []

    def transport(*a, params, **kw):
        calls.append(params)
        start = datetime.fromisoformat(params["start"])
        name = "daily_boundary_midnight" if start.hour == 4 else "daily_boundary_open"
        return json.loads(Path("tests/fixtures/" + name + ".json").read_text())["body"]

    adapter = AlpacaBars(
        transport, service.calendar, service.config["providers"]["alpaca"]["limits"]
    )
    rows = adapter.fetch_bars(
        "AAPL",
        "sid",
        "1d",
        datetime(2024, 4, 1, 13, 30, tzinfo=UTC),
        datetime(2024, 4, 1, 20, tzinfo=UTC),
    )
    assert len(rows) == 1 and rows[0].ts.hour == 13 and rows[0].ts.minute == 30
    assert datetime.fromisoformat(calls[0]["start"]).hour == 4
