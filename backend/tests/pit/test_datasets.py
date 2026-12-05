from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml
from test_content import recorded

from atsdata.providers.sec_edgar import Edgar


def test_05_day_before_filing_excludes_filing(service):
    e = Edgar(recorded, yaml.safe_load(Path("config/concepts.yaml").read_text())["concepts"])
    facts, _, _, _ = e.fundamentals("320193")
    i, _ = service.instrument("AAPL")
    service.records.save(i["instrument_id"], "fundamentals", "sec_edgar", facts)
    filing = max((f for f in facts if f["form"] == "10-Q"), key=lambda f: f["available_at"])
    accepted = datetime.fromisoformat(filing["available_at"].replace("Z", "+00:00"))
    cutoff = (
        accepted.replace(hour=23, minute=59, second=59, microsecond=0) - timedelta(days=1)
    ).isoformat()
    out = service.get_fundamentals("AAPL", as_of=cutoff)
    assert out["data"]
    assert all(
        datetime.fromisoformat(r["available_at"].replace("Z", "+00:00"))
        <= datetime.fromisoformat(cutoff)
        for r in out["data"]
    )
    assert not any(r["accession"] == filing["accession"] for r in out["data"])


def test_all_revisable_datasets_exclude_future_and_retain_restatement(service):
    i, _ = service.instrument("AAPL")
    for dataset in ("fundamentals", "earnings", "news", "sentiment", "corp_actions"):
        base = {
            "natural_key": "same",
            "event_time": "2024-01-01T00:00:00Z",
            "available_at": "2024-02-01T12:00:00Z",
            "value": 1,
        }
        revision = dict(base, available_at="2024-03-01T12:00:00Z", value=2)
        service.records.save(i["instrument_id"], dataset, "sec_edgar", [base, revision])
        old = service.records.read(i["instrument_id"], dataset, datetime(2024, 2, 15, tzinfo=UTC))
        new = service.records.read(i["instrument_id"], dataset, datetime(2024, 3, 15, tzinfo=UTC))
        assert old[0]["payload"]["value"] == 1 and new[0]["payload"]["value"] == 2


def test_reference_context_never_leaks_later_observations(service):
    from atsdata.stores.postgres.instruments import Instruments

    repo = Instruments()
    instrument = repo.search("AAPL")[0]
    instrument.sector = "Future sector"
    instrument.context_history = [
        {
            "available_at": "2026-11-12T20:00:00+00:00",
            "fields": {"sector": "Future sector"},
            "provider": "fmp",
        }
    ]
    repo.save(instrument, [])
    old = service.get_reference("AAPL", as_of="2026-11-12T19:00:00Z")
    assert old["data"]["instrument"]["sector"] is None
    assert "context_history" not in old["data"]["instrument"]
