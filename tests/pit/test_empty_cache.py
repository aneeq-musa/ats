from datetime import UTC, datetime


def test_empty_vendor_window_is_reported_without_refetch_jobs(service):
    i, _ = service.instrument("AAPL")
    start = datetime(2020, 1, 1, tzinfo=UTC)
    end = datetime(2020, 1, 2, tzinfo=UTC)
    service.records.mark_fetch(
        i["instrument_id"], "sentiment", start, end, ["marketaux"], 0, "LIMITED"
    )
    for _ in range(2):
        result = service.get_sentiment("AAPL", start=start.isoformat(), end=end.isoformat())
        assert result["meta"]["coverage"]["status"] == "LIMITED"
        assert result["meta"]["coverage"]["job_ids"] == []
        assert any(w["code"] == "NO_DATA_AS_OF" for w in result["meta"]["warnings"])
    assert service.transport.calls == 0


def test_historical_news_job_keeps_requested_window(service):
    result = service.get_news("AAPL", start="2019-06-03", end="2019-06-10")
    job = service.queue.claim("content", [2])
    assert job["payload"]["start"] == "2019-06-03"
    assert job["payload"]["end"] == "2019-06-10"
    assert result["meta"]["coverage"]["job_ids"] == [job["id"]]
