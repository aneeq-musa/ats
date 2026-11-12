from atsdata.domain.quality import compare_actions, reconcile_prices


def test_quality_flags_bad_price_missing_dividend_and_wrong_split(service):
    from datetime import UTC, datetime

    bars = service.bars.fetch_bars(
        "AAPL", "sid", "1d", datetime(2024, 1, 1, tzinfo=UTC), datetime(2024, 1, 5, tzinfo=UTC)
    )
    bad = [bars[0].model_copy(update={"close": bars[0].close * 1.1})]
    assert reconcile_prices(bad, bars, 10)["quality_grade"] == "DISPUTED"
    dividend = {"action_type": "CASH_DIVIDEND", "ex_date": "2023-12-27", "amount": 15}
    assert "MISSING_ACTION" in compare_actions([dividend], [])
    split = {"action_type": "SPLIT", "ex_date": "2020-08-31", "ratio_from": 1, "ratio_to": 4}
    assert "SPLIT_MISMATCH" in compare_actions([split], [dict(split, ratio_to=3)])
