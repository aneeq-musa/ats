from datetime import UTC, datetime, timedelta

from atsdata.domain.models import Bar, CoverageKey, Feed, TimeRange


def test_same_feed_and_timestamp_are_separate_per_provider(service):
    instrument, _ = service.instrument("AAPL")
    start = datetime(2024, 4, 1, 13, 30, tzinfo=UTC)
    end = start + timedelta(minutes=1)
    for provider, close in (("alpaca", 100.0), ("tiingo", 200.0)):
        key = CoverageKey(instrument_id=instrument["instrument_id"], dataset="bars", timeframe="1m",
                          feed="SIP", provider_id=provider)
        bar = Bar(instrument_id=instrument["instrument_id"], timeframe="1m", ts=start,
                  session_date=start.date(), open=close, high=close, low=close, close=close,
                  volume=10, feed=Feed.SIP, source=provider, available_at=end, event_time=start)
        service.store.write(key, TimeRange(start=start, end=end), [bar], provider)

    for provider, expected in (("alpaca", 100.0), ("tiingo", 200.0)):
        key = CoverageKey(instrument_id=instrument["instrument_id"], dataset="bars", timeframe="1m",
                          feed="SIP", provider_id=provider)
        bars = service.store.read(key, start, end)
        assert [(row.source, row.close) for row in bars] == [(provider, expected)]
        assert service.ledger.missing(key, start, end) == []
        result = service.get_bars(instrument["instrument_id"], "1m", start.isoformat(),
                                  end.isoformat(), feed="SIP", provider=provider)
        assert [(row["source"], row["close"]) for row in result["data"]] == [(provider, expected)]
        assert {p["provider"] for p in result["meta"]["provenance"]} == {provider}

