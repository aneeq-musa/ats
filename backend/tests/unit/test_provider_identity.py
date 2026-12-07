from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from atsdata.service.provider_identity import provider_identifier
from atsdata.stores.postgres.provider_mappings import ProviderMappings


class MappingFixture:
    def get(self, instrument, provider, kind, as_of):
        values = {("alpaca", "SYMBOL"): "APPL.EXAMPLE", ("marketaux", "SYMBOL"): "AAPL.US",
                  ("sec_edgar", "CIK"): "320193"}
        value = values.get((provider, kind))
        return {"identifier_value": value} if value else None


def test_provider_symbols_and_issuer_identifier_are_independent():
    service = SimpleNamespace(provider_mappings=MappingFixture())
    instrument = {"instrument_id": "security-1", "ticker": "AAPL", "cik": None}
    assert provider_identifier(service, instrument, "alpaca") == "APPL.EXAMPLE"
    assert provider_identifier(service, instrument, "marketaux") == "AAPL.US"
    assert provider_identifier(service, instrument, "sec_edgar", "CIK") == "320193"
    assert provider_identifier(service, instrument, "finnhub") == "AAPL"


def test_invalid_mapping_is_rejected_before_database_write():
    mappings = ProviderMappings({"providers": {"alpaca": {"capabilities": ["bars", "news"]}}})
    assert mappings.catalog()[0]["capabilities"] == ["bars", "news"]
    with pytest.raises(ValueError, match="UNKNOWN_PROVIDER"):
        mappings.add("security-1", "unknown", "SYMBOL", "AAPL", "source", datetime.now(UTC))
    with pytest.raises(ValueError, match="MAPPING_REQUIRES_EVIDENCE"):
        mappings.add("security-1", "alpaca", "SYMBOL", "AAPL", "", datetime.now(UTC))
    with pytest.raises(ValueError, match="VERIFICATION_TIME_REQUIRES_TIMEZONE"):
        mappings.add("security-1", "alpaca", "SYMBOL", "AAPL", "source", datetime.now())


def test_mapping_is_time_scoped(service):
    instrument, _ = service.instrument("AAPL")
    mappings = ProviderMappings(service.config)
    mappings.add(instrument["instrument_id"], "alpaca", "SYMBOL", "AAPL",
                 "recorded fixture", datetime.now(UTC), date(2020, 1, 1), date(2024, 1, 1))
    assert mappings.get(instrument["instrument_id"], "alpaca", "SYMBOL", date(2023, 1, 1))["identifier_value"] == "AAPL"
    assert mappings.get(instrument["instrument_id"], "alpaca", "SYMBOL", date(2024, 1, 1)) is None


def test_provider_mapping_cannot_resolve_same_identifier_to_two_instruments(service):
    from psycopg.errors import ExclusionViolation

    aapl, _ = service.instrument("AAPL")
    meta, _ = service.instrument("META")
    mappings = ProviderMappings(service.config)
    mappings.add(aapl["instrument_id"], "alpaca", "SYMBOL", "TEST", "fixture", datetime.now(UTC))
    with pytest.raises(ExclusionViolation):
        mappings.add(meta["instrument_id"], "alpaca", "SYMBOL", "TEST", "fixture", datetime.now(UTC))


def test_router_uses_each_providers_own_symbol_on_fallback():
    from atsdata.domain.models import ProviderUnavailable
    from atsdata.providers.router import BarsRouter

    calls = []

    class Provider:
        feed = "SIP"

        def __init__(self, name, fail=False):
            self.name, self.fail = name, fail

        def fetch_bars(self, symbol, *args):
            calls.append((self.name, symbol))
            if self.fail:
                raise ProviderUnavailable()
            return []

    config = {"routing": {"bars": {"primary": "alpaca", "fallback": ["other"]}},
              "providers": {"alpaca": {"enabled": True}, "other": {"enabled": True}}}
    router = BarsRouter({"alpaca": Provider("alpaca", True), "other": Provider("other")}, config)
    router.fetch_bars("AAPL", "security", "1m", None, None,
                      provider_symbols={"alpaca": "APPL.ONE", "other": "APPLE.TWO"})
    assert calls == [("alpaca", "APPL.ONE"), ("other", "APPLE.TWO")]


def test_news_ingestion_uses_independent_provider_mappings(monkeypatch):
    from atsdata.workers import content

    calls, saved = [], []

    class News:
        def __init__(self, name):
            self.id = name

        def news(self, symbol, start, end):
            calls.append((self.id, symbol))
            return [{"natural_key": self.id}]

    class Market:
        def fetch(self, symbol, start, end):
            calls.append(("marketaux", symbol))
            return [{"natural_key": "marketaux"}], []

    class Records:
        def save(self, instrument_id, dataset, provider, rows):
            saved.append((instrument_id, dataset, provider))

        def read(self, instrument_id, dataset):
            return []

        def mark_fetch(self, *args):
            pass

    monkeypatch.setattr(content, "AlpacaNews", lambda transport: News("alpaca"))
    monkeypatch.setattr(content, "Finnhub", lambda transport: News("finnhub"))
    monkeypatch.setattr(content, "Marketaux", lambda transport: Market())
    instrument = {"instrument_id": "security-1", "ticker": "AAPL", "timezone": "UTC",
                  "instrument_type": "COMMON_STOCK"}
    service = SimpleNamespace(provider_mappings=MappingFixture(), records=Records(),
                              transport=None, instrument=lambda _query: (instrument, {}))
    content.ingest(service, "security-1", "news", "2026-01-01", "2026-01-02")
    assert calls == [("alpaca", "APPL.EXAMPLE"), ("finnhub", "AAPL"), ("marketaux", "AAPL.US")]
    assert all(row[0] == "security-1" for row in saved)
    assert {row[2] for row in saved} == {"alpaca", "finnhub", "marketaux"}
