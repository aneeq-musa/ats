import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from atsdata.providers.content import AlpacaNews, Finnhub, Marketaux
from atsdata.providers.sec_edgar import Edgar


def fixture(name):
    return json.loads(Path(f"tests/fixtures/{name}.json").read_text())["body"]


def recorded(provider, method, url, **kwargs):
    if url.endswith("companyfacts/CIK0000320193.json"):
        return fixture("sec_companyfacts")
    if url.endswith("CIK0000320193.json"):
        return fixture("sec_submissions")
    if "submissions-001.json" in url:
        return fixture("sec_archive_CIK0000320193-submissions-001.json")
    if "/stock/earnings" in url:
        return fixture("finnhub_earnings")
    if "/calendar/earnings" in url:
        return fixture("finnhub_calendar")
    if "/company-news" in url:
        return fixture("finnhub_news")
    if provider == "alpaca" and kwargs.get("params", {}).get("page_token"):
        return {"news": [], "next_page_token": None}
    return fixture("marketaux_news" if provider == "marketaux" else "news_aapl")


def test_edgar_acceptance_join_and_concepts():
    e = Edgar(recorded, yaml.safe_load(Path("config/concepts.yaml").read_text())["concepts"])
    facts, filings, unjoined, unmapped = e.fundamentals("320193")
    assert len(facts) > 100
    assert any(f["concept"] == "revenue" and f["taxonomy_tag"] == "Revenues" for f in facts)
    assert any(
        f["concept"] == "revenue"
        and f["taxonomy_tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
        for f in facts
    )
    assert all("T" in f["available_at"] and f["accession"] for f in facts)
    assert e.earnings(filings)
    assert unmapped


def test_news_and_vendor_sentiment_contracts():
    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = datetime(2026, 11, 12, tzinfo=UTC)
    for adapter in (AlpacaNews(recorded), Finnhub(recorded)):
        rows = adapter.news("AAPL", start, end)
        assert rows and all("publisher" in r and r["provider"] == adapter.id for r in rows)
        assert not any("content" in r for r in rows)
    news, scores = Marketaux(recorded).fetch("AAPL", start, end)
    assert len(news) == 3 and scores
    assert all(-1 <= r["score"] <= 1 and r["scorer_id"] == "marketaux" for r in scores)
    assert (
        AlpacaNews(recorded).news("AAPL", start, end)[0]["related_symbols"]
        == fixture("news_aapl")["news"][0]["symbols"]
    )
    assert "AAPL" in Finnhub(recorded).news("AAPL", start, end)[0]["related_symbols"]
    assert all(
        "sentiment_score" not in entity and "highlights" not in entity
        for row in news
        for entity in row["entities"]
    )
    assert any(entity.get("match_score", 0) > 1 for row in news for entity in row["entities"])
    estimates = Finnhub(recorded).earnings("AAPL", start, end)
    assert all(r["estimates"] == "LATEST_ONLY" for r in estimates)


@pytest.mark.live
@pytest.mark.parametrize("provider", ["sec_edgar", "finnhub", "marketaux", "alpaca", "openfigi"])
def test_live_content_contract(provider):
    if os.environ.get("ATS_LIVE_TESTS") != "1":
        pytest.skip("explicit live opt-in required")
    from atsdata.runtime import create_service

    s = create_service()
    start = datetime(2026, 11, 10, tzinfo=UTC)
    end = datetime(2026, 11, 11, tzinfo=UTC)
    if provider == "sec_edgar":
        e = Edgar(s.transport, yaml.safe_load(Path("config/concepts.yaml").read_text())["concepts"])
        facts, filings, _, _ = e.fundamentals("320193")
        assert facts and e.earnings(filings)
    elif provider == "finnhub":
        assert Finnhub(s.transport).earnings("AAPL", start, end)
        rows = Finnhub(s.transport).news("AAPL", start, end)
        assert rows and all(isinstance(r["related_symbols"], list) for r in rows)
    elif provider == "marketaux":
        news, scores = Marketaux(s.transport).fetch("AAPL", start, end)
        assert len(news) <= 3
        assert all(isinstance(row["entities"], list) for row in news)
        assert all("highlights" not in entity for row in news for entity in row["entities"])
        assert all(-1 <= r["score"] <= 1 for r in scores)
    elif provider == "alpaca":
        rows = AlpacaNews(s.transport).news("AAPL", start, end)
        assert rows and all(isinstance(r["related_symbols"], list) for r in rows)
    else:
        result = s.transport(
            "openfigi",
            "POST",
            "https://api.openfigi.com/v3/mapping",
            json=[{"idType": "TICKER", "idValue": "QQQ", "exchCode": "US"}],
        )
        assert result[0]["data"][0]["securityType"] == "ETP"


def test_fmp_reference_recorded_contract():
    from atsdata.providers.fmp import FMPReference

    metadata = {
        "feed": "UNKNOWN",
        "license_class": "PERSONAL",
        "history_start": None,
        "cost_model": "free profile",
    }
    adapter = FMPReference(lambda *a, **k: fixture("fmp_profile_SPCX"), metadata)
    assert adapter.profile("SPCX")["ipoDate"] == "2026-06-12"
    assert adapter.limits()["history_start"] is None


@pytest.mark.live
def test_live_fmp_reference():
    if os.environ.get("ATS_LIVE_TESTS") != "1":
        pytest.skip("explicit live opt-in required")
    from atsdata.providers.fmp import FMPReference
    from atsdata.runtime import create_service

    service = create_service()
    adapter = FMPReference(service.transport, service.config["providers"]["fmp"])
    assert adapter.profile("SPCX")["ipoDate"] == "2026-06-12"


def test_sec_delisting_primary_filing_parser():
    index = json.loads(Path("tests/fixtures/sec_bbby_delisting_index.json").read_text())
    e = Edgar(lambda *a, **k: Path("tests/fixtures/sec_bbby_delisting.html").read_text(), {})
    rows, unparsed = e.delistings("886158", [index])
    assert not unparsed and rows[0]["ex_date"] == "2023-05-03"
    assert rows[0]["available_at"] == "2023-04-25T21:16:59.000Z"
    assert rows[0]["instrument_status"] == "SUSPENDED"
