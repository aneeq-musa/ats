from datetime import date, datetime


def actions(service, symbol, a, b):
    i, _ = service.instrument(symbol)
    rows = service.actions.fetch(symbol, date.fromisoformat(a), date.fromisoformat(b))
    service.records.save(i["instrument_id"], "corp_actions", "alpaca", rows)
    return rows


def test_09_ge_reverse_split(service):
    action = actions(service, "GE", "2021-07-01", "2021-08-10")
    assert any(
        a["ratio_from"] == 8 and a["ratio_to"] == 1 and a["ex_date"] == "2021-08-02" for a in action
    )
    raw = service.get_bars("GE", "1d", "2021-07-30", "2021-07-31", max_wait_ms=30000)["data"][0]
    split = service.get_bars("GE", "1d", "2021-07-30", "2021-07-31", adjustment="SPLIT")["data"][0]
    assert raw["close"] == 12.95 and raw["volume"] == 64921265
    assert split["close"] == 103.6 and split["volume"] == 8115158


def test_10_cost_special_dividend(service):
    rows = actions(service, "COST", "2023-12-01", "2024-01-15")
    assert any(
        r.get("special") and r["amount"] == 15 and r["ex_date"] == "2023-12-27" for r in rows
    )
    raw = service.get_bars("COST", "1d", "2023-12-26", "2023-12-27", max_wait_ms=30000)["data"][0][
        "close"
    ]
    split = service.get_bars("COST", "1d", "2023-12-26", "2023-12-27", adjustment="SPLIT")["data"][
        0
    ]["close"]
    total = service.get_bars("COST", "1d", "2023-12-26", "2023-12-27", adjustment="SPLIT_DIVIDEND")[
        "data"
    ][0]["close"]
    assert raw == split and abs(total / raw - 0.977765) < 0.000001


def test_11_ticker_history_continuity(service):
    a = service.resolve_instrument("FB", as_of="2022-01-10")["data"]["instrument"]
    b = service.resolve_instrument("META", as_of="2022-01-10")["data"]["instrument"]
    assert a["instrument_id"] == b["instrument_id"]
    rows = service.get_bars("META", "1d", "2022-06-06", "2022-06-11", max_wait_ms=30000)["data"]
    june9 = [r for r in rows if r["session_date"] == "2022-06-09"]
    assert len(june9) == 1 and june9[0]["close"] == 184


def test_12_when_issued_hidden_by_default(service):
    default = service.get_bars("GEHC", "1d", "2022-12-27", "2023-01-06", max_wait_ms=30000)["data"]
    included = service.get_bars(
        "GEHC", "1d", "2022-12-27", "2023-01-06", include_when_issued=True, max_wait_ms=30000
    )["data"]
    # Explicit include widens fetch before the regular-way listing date for when-issued data.
    assert all(r["session_date"] >= "2023-01-04" for r in default)
    assert any("WHEN_ISSUED" in r["flags"] for r in included)


def test_13_spin_off_factor_measured_reference(service):
    actions(service, "GE", "2022-12-01", "2023-01-10")
    service.get_bars(
        "GEHC", "1d", "2022-12-27", "2023-01-05", include_when_issued=True, max_wait_ms=30000
    )
    raw = service.get_bars("GE", "1d", "2023-01-03", "2023-01-04", max_wait_ms=30000)["data"][0][
        "close"
    ]
    total = service.get_bars("GE", "1d", "2023-01-03", "2023-01-04", adjustment="SPLIT_DIVIDEND")[
        "data"
    ][0]["close"]
    factor = total / raw
    assert abs(factor / 0.77839 - 1) < 0.005 and abs(factor / 0.78064 - 1) < 0.005
    assert abs(factor - 0.78034) < 0.00001


def test_14_bbby_suspension_and_retention(service):
    import json
    from pathlib import Path

    from atsdata.providers.sec_edgar import Edgar

    i, _ = service.instrument("BBBY")
    index = json.loads(Path("tests/fixtures/sec_bbby_delisting_index.json").read_text())
    e = Edgar(lambda *a, **k: Path("tests/fixtures/sec_bbby_delisting.html").read_text(), {})
    events, _ = e.delistings("886158", [index])
    service.records.save(i["instrument_id"], "corp_actions", "sec_edgar", events)
    assert service.get_corporate_actions("BBBY")["data"][0]["action_type"] == "DELISTING"
    current = service.resolve_instrument("BBBY")["data"]["instrument"]
    assert current["status"] == "SUSPENDED"
    earlier = service.resolve_instrument("BBBY", as_of="2023-05-02")["data"]["instrument"]
    assert earlier["status"] == "ACTIVE"
    rows = service.get_bars("BBBY", "1d", "2023-04-24", "2023-05-10", max_wait_ms=30000)["data"]
    assert rows[-1]["session_date"] == "2023-05-02"
    assert current["instrument_id"] == earlier["instrument_id"]


def test_15_halt_hole_no_refetch_loop(service):
    first = service.get_bars("SPY", "1m", "2020-03-09T09:30", "2020-03-09T10:00", max_wait_ms=30000)
    count = service.transport.calls
    service.get_bars("SPY", "1m", "2020-03-09T09:30", "2020-03-09T10:00", max_wait_ms=30000)
    assert service.transport.calls == count
    holes = service.data_status("SPY")["data"]["holes"]
    assert any(h["reason"] == "HALT" and h["minutes"] == 14 for h in holes)
    assert len(first["data"]) == 16


def test_data_status_reports_oldest_stored_bar_by_timeframe_and_feed(service):
    result = service.get_bars("AAPL", "1d", "2025-04-01", "2025-04-04", max_wait_ms=30000)
    assert result["data"]
    status = service.data_status("AAPL", dataset="bars")["data"]
    bounds = status["bar_bounds"]
    assert set(bounds) == {"bars_1d"}
    assert set(bounds["bars_1d"]) == {"SIP"}
    assert datetime.fromisoformat(bounds["bars_1d"]["SIP"]["oldest_bar_at"]) == datetime.fromisoformat(
        result["data"][0]["ts"]
    )
    assert "bar_bounds" not in service.data_status("AAPL", dataset="news")["data"]


def test_16_dst(service):
    for day, hour in [("2026-03-06", 14), ("2026-03-09", 13), ("2026-11-02", 14)]:
        assert service.calendar.bounds(date.fromisoformat(day)).start.hour == hour


def test_17_etf(service):
    assert service.resolve_instrument("QQQ")["data"]["instrument"]["instrument_type"] == "ETF"
    assert service.get_bars("SPY", "1d", "2025-01-02", "2025-01-08", max_wait_ms=30000)["data"]
    rows = actions(service, "SPY", "2025-01-01", "2025-12-31")
    assert any(
        r["action_type"] == "CASH_DIVIDEND" and r["amount"] > 0 and r["ex_date"] for r in rows
    )
    assert service.get_fundamentals("SPY")["data"]["status"] == "NOT_APPLICABLE"
    assert service.get_earnings("SPY")["data"]["status"] == "NOT_APPLICABLE"


def test_18_feed_purity(service):
    service.get_bars("AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51", max_wait_ms=30000)
    out = service.get_bars(
        "AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51", feed="MULTI_VENUE_PARTIAL"
    )
    assert not out["data"] and out["meta"]["coverage"]["status"] != "COMPLETE"
