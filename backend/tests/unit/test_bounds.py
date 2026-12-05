"""Regression for a fully hydrated instrument overflowing snapshot/status metadata."""

import copy
import json

import pytest

from atsdata.tools.bounds import Bounds
from atsdata.tools.presentation import serialize
from atsdata.tools.schemas import SnapshotRequest


def envelope(data, sources=None, status="COMPLETE"):
    return {
        "data": data,
        "meta": {
            "coverage": {"status": status, "available": [], "missing": []},
            "provenance": sources or [],
            "warnings": [],
            "page": {"next": None},
        },
    }


def test_large_snapshot_keeps_inline_data_status_and_full_export(tmp_path):
    sources = [
        dict(
            provider="alpaca",
            dataset="bars",
            feed="SIP",
            quality_grade="SINGLE_SOURCE",
            served_from="STORE",
            fetched_at=f"2026-11-12T12:{n // 60:02}:{n % 60:02}Z",
            range_or_count={"start": str(n), "end": str(n + 1)},
        )
        for n in range(200)
    ]
    ranges = [
        dict(
            feed="SIP",
            status="COMPLETE",
            quality_grade="SINGLE_SOURCE",
            **{"from": str(n), "to": str(n + 1)},
        )
        for n in range(200)
    ]
    jobs = [
        dict(
            id=n,
            state="FAILED" if n == 3 else "DONE",
            error="INCOMPLETE_CHUNK" if n == 3 else None,
            progress=None,
            kind="bars",
            priority=2,
        )
        for n in range(300)
    ]
    candles = [dict(ts=f"2026-01-{n % 28 + 1:02}T14:30:00Z", close=100 + n) for n in range(251)]
    original = envelope(
        {
            "reference": envelope({"ticker": "AAPL"}),
            "daily_bars": envelope(candles, sources[:1]),
            "news": envelope([{"headline": "Measured news"}]),
            "sentiment": envelope([{"score": 0.1}], status="LIMITED"),
            "coverage": envelope(
                {"datasets": {"bars_1m": ranges}, "hydration_jobs": jobs}, sources, "LIMITED"
            ),
        },
        sources,
        "LIMITED",
    )
    bounds = Bounds(
        tmp_path, "synthetic-test-key", {"max_inline_rows": 500, "max_response_bytes": 250000}
    )
    out = bounds.apply(copy.deepcopy(original), "get_snapshot", {"instrument": "AAPL"})
    assert out["data"]["daily_bars"]["data"] == candles
    assert out["data"]["reference"]["data"]["ticker"] == "AAPL"
    assert out["data"]["sentiment"]["meta"]["coverage"]["status"] == "LIMITED"
    status = out["data"]["coverage"]["data"]
    assert status["hydration_job_summary"]["by_state"] == {"DONE": 299, "FAILED": 1}
    assert status["hydration_jobs"][0]["id"] == 3
    assert status["datasets"]["bars_1m"]["range_count"] == 200
    assert len(serialize(out).encode()) < 100000
    path = bounds.download(out["meta"]["download"]["url"].split("/")[-1])
    full = json.loads(path.read_text())
    assert len(full["data"]["coverage"]["data"]["hydration_jobs"]) == 300
    assert len(full["data"]["coverage"]["meta"]["provenance"]) == 200
    assert out["meta"]["provenance"][0]["fetched_at"] == sources[0]["fetched_at"]
    assert out["meta"]["provenance"][0]["last_fetched_at"] == sources[-1]["fetched_at"]
    status_result = bounds.apply(
        copy.deepcopy(original["data"]["coverage"]), "data_status", {"instrument": "AAPL"}
    )
    assert status_result["data"]["hydration_job_summary"]["total"] == 300
    assert len(serialize(status_result).encode()) < 15000


def test_byte_trimming_keeps_list_cursor_at_first_omitted_row(tmp_path):
    bounds = Bounds(
        tmp_path, "synthetic-test-key", {"max_inline_rows": 500, "max_response_bytes": 60000}
    )
    rows = [{"id": n, "headline": "x" * 1000} for n in range(30)]
    out = bounds.apply(envelope(rows), "get_news", {"instrument": "AAPL"})
    count = len(out["data"])
    assert 0 < count < len(rows)
    assert bounds.verify(out["meta"]["page"]["next"])["offset"] == count
    assert out["meta"]["inline"]["truncated"]


def test_snapshot_requires_explicit_instrument():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        SnapshotRequest.model_validate({})
    assert SnapshotRequest.model_validate({"instrument": "AAPL"}).instrument == "AAPL"


def test_incomplete_worker_chunk_has_safe_specific_error_code():
    from types import SimpleNamespace

    from atsdata.domain.models import IncompleteChunk
    from atsdata.workers.runner import _handle

    service = SimpleNamespace(get_bars=lambda **kwargs: envelope([], status="PARTIAL"))
    with pytest.raises(IncompleteChunk) as caught:
        _handle(service, {"kind": "bars", "payload": {"instrument": "AAPL", "timeframe": "1m"}})
    assert caught.value.code == "INCOMPLETE_CHUNK"


def test_tick_export_keeps_vendor_token_separate_from_inline_cursor(tmp_path):
    bounds = Bounds(tmp_path, "test-key", {"max_inline_rows": 2, "max_response_bytes": 250000})
    original = envelope([{"price": i} for i in range(4)], status="PARTIAL")
    original["meta"]["page"]["next"] = "vendor-continuation"
    out = bounds.apply(original, "get_ticks", {"instrument": "AAPL"})
    assert len(out["data"]) == 2
    assert out["meta"]["page"]["next_page_token"] == "vendor-continuation"
    assert bounds.verify(out["meta"]["page"]["next"])["offset"] == 2
    token = out["meta"]["download"]["url"].split("/")[-1]
    exported = json.loads(bounds.download(token).read_text())
    assert len(exported["data"]) == 4
    assert exported["meta"]["page"]["next_page_token"] == "vendor-continuation"


def test_snapshot_near_byte_limit_keeps_most_chart_bars(tmp_path):
    rows = [{"close": i, "comment": "x" * 512} for i in range(100)]
    result = envelope({"daily_bars": envelope(rows)})
    budget = len(serialize(result).encode()) - 1000
    bounds = Bounds(
        tmp_path, "test-key", {"max_inline_rows": 500, "max_response_bytes": 50000 + 2 * budget}
    )
    compact = bounds.apply(result, "get_snapshot", {"instrument": "AAPL"})
    assert len(serialize(compact).encode()) <= budget
    bars = compact["data"]["daily_bars"]
    assert 90 < len(bars["data"]) < 100
    assert bars["meta"]["inline"]["total_rows"] == 100


def test_full_bar_json_export_contains_rows_beyond_inline_limit(tmp_path):
    bounds = Bounds(tmp_path, "test-key", {"max_inline_rows": 2, "max_response_bytes": 250000})
    rows = [{"close": i} for i in range(6)]
    out = bounds.apply(envelope(rows), "get_bars", {"instrument": "MSFT", "export_format": "json"})
    assert out["data"] == rows[:2]
    handle = out["meta"]["download"]
    assert handle["rows"] == 6
    assert json.loads(bounds.download(handle["url"].split("/")[-1]).read_text())["data"] == rows
