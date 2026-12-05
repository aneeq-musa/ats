import pytest
from pydantic import ValidationError

from atsdata.domain.news import classify_article
from atsdata.tools.schemas import NewsRequest, SnapshotRequest

APPLE = {
    "instrument_id": "apple",
    "ticker": "AAPL",
    "name": "Apple Inc.",
    "sector": "Technology",
    "industry": "Consumer Electronics",
}
NVIDIA = {
    "instrument_id": "nvidia",
    "ticker": "NVDA",
    "name": "NVIDIA Corporation",
    "sector": "Technology",
    "industry": "Semiconductors",
}


def test_direct_company_headline_and_context_are_separate():
    direct = classify_article(
        {"headline": "Apple launches new devices", "summary": ""}, APPLE, [NVIDIA]
    )
    assert direct["category"] == "company" and direct["relevance"] == 0.95
    context = classify_article({"headline": "Nvidia earnings rise", "summary": ""}, APPLE, [NVIDIA])
    assert context["category"] == "context" and context["context_type"] == "sector_peer"
    assert context["relevance"] == 0.4
    assert (
        classify_article({"headline": "Duolingo CEO discusses reminders"}, APPLE, [NVIDIA])[
            "category"
        ]
        == "unrelated"
    )


def test_summary_only_mentions_do_not_become_main_company_news():
    row = classify_article({"headline": "Nvidia rallies", "summary": "Apple also advanced."}, APPLE)
    assert row["category"] == "context" and row["relevance"] == 0.6
    assert row["context_type"] == "company_mention"


@pytest.mark.parametrize(
    "headline", ["Pineapple exports rise", "An application update", "A stock moves higher"]
)
def test_substrings_and_ambiguous_short_tickers_are_not_direct(headline):
    instrument = (
        APPLE
        if headline != "A stock moves higher"
        else dict(APPLE, ticker="A", name="Agilent Technologies Inc.")
    )
    assert classify_article({"headline": headline}, instrument)["category"] != "company"


def test_explicit_ticker_and_safe_vendor_name_evidence():
    assert classify_article({"headline": "$AAPL climbs"}, APPLE)["category"] == "company"
    assert classify_article({"headline": "(AAPL) results are out"}, APPLE)["relevance"] == 0.9
    assert (
        classify_article({"headline": "AAPL earnings beat expectations"}, APPLE)["category"]
        == "company"
    )
    assert (
        classify_article({"headline": "Nvidia rallies", "related_symbols": ["AAPL"]}, APPLE)[
            "category"
        ]
        == "unrelated"
    )
    row = {
        "headline": "Google releases a product",
        "entities": [{"symbol": "GOOGL", "name": "Google LLC"}],
    }
    google = dict(APPLE, ticker="GOOGL", name="Alphabet Inc.")
    # Exact entity name is used; no inferred relationship from a vendor ticker tag alone.
    row["headline"] = "Google LLC releases a product"
    assert classify_article(row, google)["category"] == "company"


def test_vendor_sector_evidence_is_not_inferred_from_ticker_association():
    row = {
        "headline": "Nvidia demand surges",
        "entities": [{"symbol": "NVDA", "name": "Nvidia Corporation", "industry": "Technology"}],
    }
    assert classify_article(row, APPLE)["context_type"] == "sector_peer"
    assert classify_article(row, dict(APPLE, sector=None, industry=None))["category"] == "unrelated"


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan")])
def test_relevance_schema_rejects_invalid_values(value):
    for model in (NewsRequest, SnapshotRequest):
        with pytest.raises(ValidationError):
            model.model_validate({"instrument": "AAPL", "min_relevance": value})


def test_measured_sec_name_punctuation_and_domain_suffixes():
    cola = dict(APPLE, ticker="KO", name="COCA COLA CO")
    assert (
        classify_article({"headline": "Coca-Cola announces earnings"}, cola)["category"]
        == "company"
    )
    amazon = dict(APPLE, ticker="AMZN", name="AMAZON COM INC")
    assert classify_article({"headline": "Amazon reports sales"}, amazon)["category"] == "company"


def test_branded_prefix_requires_vendor_association_and_common_words_are_guarded():
    meta = dict(APPLE, ticker="META", name="Meta Platforms, Inc.")
    row = {"headline": "Meta announces earnings", "related_symbols": ["META"]}
    assert classify_article(row, meta)["relevance"] == 0.85
    assert classify_article(dict(row, related_symbols=[]), meta)["category"] != "company"
    now = dict(APPLE, ticker="NOW", name="ServiceNow Inc.")
    assert classify_article({"headline": "What NOW for stocks?"}, now)["category"] != "company"
    assert classify_article({"headline": "$NOW releases results"}, now)["category"] == "company"
    bank = dict(APPLE, ticker="BAC", name="Bank of America Corporation")
    assert (
        classify_article({"headline": "Bank stocks rise", "related_symbols": ["BAC"]}, bank)[
            "category"
        ]
        != "company"
    )


def test_full_company_name_evidence_takes_priority_over_ticker():
    assert (
        classify_article({"headline": "Apple (AAPL) announces new devices"}, APPLE)["relevance"]
        == 0.95
    )
