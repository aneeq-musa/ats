from datetime import UTC, datetime

from atsdata.domain.models import CoverageKey


def test_unregistered_temp_is_invisible_and_checksum_detects_damage(service):
    out = service.get_bars("AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51", max_wait_ms=30000)
    (service.store.root / "orphan.parquet.tmp").write_bytes(b"incomplete")
    i = out["meta"]["instrument"]
    key = CoverageKey(instrument_id=i["instrument_id"], dataset="bars", timeframe="1m", feed="SIP")
    rows = service.store.read(
        key, datetime(2024, 4, 1, tzinfo=UTC), datetime(2024, 4, 2, tzinfo=UTC)
    )
    assert len(rows) == 21
    assert all(r["valid"] for r in service.store.verify())
    from pathlib import Path

    Path(service.store.verify()[0]["path"]).write_bytes(b"corrupt")
    assert not service.store.verify()[0]["valid"]


def test_data_version_stable_across_vendor_then_store(service):
    args = ("AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51")
    first = service.get_bars(*args, max_wait_ms=30000)
    second = service.get_bars(*args)
    assert first["meta"]["data_version"] == second["meta"]["data_version"]
