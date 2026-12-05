from datetime import UTC, datetime

from atsdata.domain.models import Instrument
from atsdata.tools.bounds import Bounds
from atsdata.tools.dispatcher import Dispatcher


def seed(service):
    i, _ = service.instrument("AAPL")
    instrument = service.resolver.repository.search("AAPL")[0]
    instrument.sector = "Technology"
    instrument.context_history = [
        {"available_at": "2026-11-10T00:00:00+00:00", "fields": {"sector": "Technology"}}
    ]
    service.resolver.repository.save(instrument, [])
    peer = Instrument(
        instrument_id="news-nvidia",
        issuer_id="news-nvidia",
        ticker="NVDA",
        name="NVIDIA Corporation",
        primary_exchange="XNAS",
        sector="Technology",
        source="sec_edgar",
        fetched_at=datetime(2026, 11, 10, tzinfo=UTC),
        context_history=[
            {"available_at": "2026-11-10T00:00:00+00:00", "fields": {"sector": "Technology"}}
        ],
    )
    service.resolver.repository.save(peer, [])
    headlines = [
        ("Apple launches devices", "", "direct"),
        ("$AAPL rises", "", "ticker"),
        ("Nvidia earnings rise", "", "context"),
        ("Duolingo CEO discusses reminders", "", "unrelated"),
        ("Broader market report", "Apple shares also advanced.", "mention"),
    ]
    rows = []
    for headline, summary, key in headlines:
        rows.append(
            dict(
                natural_key=key,
                url="https://example.test/" + key,
                headline=headline,
                summary=summary,
                publisher="Recorded publisher",
                provider="alpaca",
                event_time="2026-11-11T12:00:00+00:00",
                published_at="2026-11-11T12:00:00+00:00",
                available_at="2026-11-11T12:01:00+00:00",
            )
        )
    service.records.save(i["instrument_id"], "news", "alpaca", rows)
    return i, rows


def test_relevance_scope_and_threshold_before_limit_on_existing_cache(service):
    seed(service)
    main = service.get_news("AAPL")
    assert {r["natural_key"] for r in main["data"]} == {"direct", "ticker"}
    context = service.get_news("AAPL", scope="context")
    assert {r["natural_key"] for r in context["data"]} == {"context", "mention"}
    assert len(service.get_news("AAPL", scope="all")["data"]) == 4
    strict = service.get_news("AAPL", min_relevance=0.94, limit=1)
    assert [r["natural_key"] for r in strict["data"]] == ["direct"]
    assert service.get_news("AAPL", scope="context", min_relevance=0.7)["data"] == []
    assert service.get_news("AAPL", min_relevance=1)["data"] == []
    assert main["meta"]["news_filter"]["excluded_unverified"] == 1
    assert service.transport.calls == 0
    assert service.queue.for_instrument(main["meta"]["instrument"]["instrument_id"]) == []
    assert main["meta"]["data_version"] == service.get_news("AAPL")["meta"]["data_version"]
    assert main["meta"]["data_version"] != strict["meta"]["data_version"]


def test_peer_sector_evidence_and_article_revisions_respect_as_of(service):
    i, rows = seed(service)
    before = service.get_news("AAPL", scope="all", as_of="2026-11-09T00:00:00Z")
    assert before["data"] == []
    assert service.get_news("AAPL", scope="context", as_of="2026-11-11T13:00:00Z")["data"]
    peer = service.resolver.repository.search("news-nvidia")[0]
    peer.context_history[0]["available_at"] = "2026-11-12T00:00:00+00:00"
    service.resolver.repository.save(peer, [])
    context = service.get_news("AAPL", scope="context", as_of="2026-11-11T13:00:00Z")
    assert [r["natural_key"] for r in context["data"]] == ["mention"]
    revised = dict(
        rows[0], headline="Unrelated revised headline", available_at="2026-11-12T00:00:00+00:00"
    )
    service.records.save(i["instrument_id"], "news", "alpaca", [revised])
    old = service.get_news("AAPL", as_of="2026-11-11T13:00:00Z")
    assert any(r["headline"] == rows[0]["headline"] for r in old["data"])
    assert not any(r["natural_key"] == "direct" for r in service.get_news("AAPL")["data"])


def test_duplicate_url_keeps_strongest_evidence_and_all_providers(service):
    i, rows = seed(service)
    second = dict(
        rows[0], headline="Broader market report", summary="Apple shares rise.", provider="finnhub"
    )
    service.records.save(i["instrument_id"], "news", "finnhub", [second])
    out = service.get_news("AAPL")
    direct = next(r for r in out["data"] if r["natural_key"] == "direct")
    assert direct["category"] == "company"
    assert set(direct["contributing_providers"]) == {"alpaca", "finnhub"}


def test_snapshot_separates_news_and_applies_threshold_to_both_sections(service, tmp_path):
    seed(service)
    dispatcher = Dispatcher(service, Bounds(tmp_path, "synthetic-test-key", service.dataset_config))
    snapshot = dispatcher.call("get_snapshot", {"instrument": "AAPL", "bars_days": 1})
    assert {r["natural_key"] for r in snapshot["data"]["news"]["data"]} == {"direct", "ticker"}
    assert {r["natural_key"] for r in snapshot["data"]["news_context"]["data"]} == {
        "context",
        "mention",
    }
    strict = dispatcher.call(
        "get_snapshot", {"instrument": "AAPL", "bars_days": 1, "min_relevance": 0.94}
    )
    assert len(strict["data"]["news"]["data"]) == 1
    assert strict["data"]["news_context"]["data"] == []


def test_selected_ticker_changes_the_main_news_feed(service):
    _, rows = seed(service)
    service.records.save("news-nvidia", "news", "alpaca", rows)
    nvda = service.get_news("NVDA")
    assert {r["natural_key"] for r in nvda["data"]} == {"context"}
    assert all(r["relevance_evidence"]["selected_ticker"] == "NVDA" for r in nvda["data"])
    apple = service.get_news("AAPL")
    assert {r["natural_key"] for r in apple["data"]} == {"direct", "ticker"}


def test_metadata_enrichment_retains_the_older_article_version(service):
    i, rows = seed(service)
    enriched = dict(
        rows[0], related_symbols=["AAPL"], entities=[{"symbol": "AAPL", "name": "Apple Inc."}]
    )
    service.records.save(i["instrument_id"], "news", "alpaca", [enriched])
    old = service.get_news("AAPL", as_of="2026-11-11T13:00:00Z")
    assert "entities" not in next(r for r in old["data"] if r["natural_key"] == "direct")
    current = service.get_news("AAPL")
    assert (
        next(r for r in current["data"] if r["natural_key"] == "direct")["entities"][0]["symbol"]
        == "AAPL"
    )


def test_syndicated_titles_merge_but_recurring_titles_on_different_days_do_not(service):
    i, rows = seed(service)
    duplicate = dict(
        rows[0], natural_key="syndicated", url="https://other.test/story", provider="finnhub"
    )
    service.records.save(i["instrument_id"], "news", "finnhub", [duplicate])
    direct = [r for r in service.get_news("AAPL")["data"] if r["headline"] == rows[0]["headline"]]
    assert len(direct) == 1
    assert set(direct[0]["alternate_urls"]) == {rows[0]["url"], duplicate["url"]}
    assert set(direct[0]["contributing_providers"]) == {"alpaca", "finnhub"}
    next_day = dict(
        duplicate,
        natural_key="next-day",
        url="https://other.test/next",
        published_at="2026-11-12T12:00:00+00:00",
        event_time="2026-11-12T12:00:00+00:00",
        available_at="2026-11-12T12:01:00+00:00",
    )
    service.records.save(i["instrument_id"], "news", "finnhub", [next_day])
    assert (
        len([r for r in service.get_news("AAPL")["data"] if r["headline"] == rows[0]["headline"]])
        == 2
    )
