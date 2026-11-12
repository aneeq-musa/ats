from datetime import UTC, datetime

from atsdata.domain.models import CoverageKey
from atsdata.stores.bars_parquet import ParquetStore
from atsdata.stores.postgres.db import connect
from atsdata.stores.restore import export_manifest, restore_manifest


def test_restore_drill_rebuilds_manifest_and_ledger(service, tmp_path):
    expected = service.get_bars(
        "AAPL", "1m", "2024-04-01T09:30", "2024-04-01T09:51", max_wait_ms=30000
    )
    bundle = tmp_path / "backup"
    report = export_manifest(bundle)
    assert report["files"] > 0
    with connect() as c:
        c.execute("TRUNCATE bar_files,data_coverage")
    restore_manifest(bundle, tmp_path / "restored-volume")
    new_store = ParquetStore(str(tmp_path / "restored-volume"))
    assert all(row["valid"] for row in new_store.verify())
    sid = expected["meta"]["instrument"]["instrument_id"]
    rows = new_store.read(
        CoverageKey(instrument_id=sid, dataset="bars", timeframe="1m", feed="SIP"),
        datetime(2024, 4, 1, 13, 30, tzinfo=UTC),
        datetime(2024, 4, 1, 13, 51, tzinfo=UTC),
    )
    assert [r.close for r in rows] == [r["close"] for r in expected["data"]]
