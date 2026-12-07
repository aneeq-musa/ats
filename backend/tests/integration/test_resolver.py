import json
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from atsdata.service.resolver import Resolver
from atsdata.stores.postgres.db import connect, migrate
from atsdata.stores.postgres.instruments import Instruments


def test_reference_exit_criteria():
    migrate()
    with connect() as c:
        c.execute("TRUNCATE instrument_identifier, instruments CASCADE")
    r = Resolver(Instruments())
    body = json.loads(Path("tests/fixtures/sec_tickers.json").read_text())["body"]
    # Keep the test bounded while using real registry rows.
    body["data"] = [x for x in body["data"] if x[2] in ("AAPL", "GOOG", "GOOGL", "META", "SPCX")]
    r.seed_sec(body, datetime.now(UTC))
    r.apply_reference_events(
        yaml.safe_load(Path("config/reference_events.yaml").read_text())["events"]
    )
    for query in ("Apple", "AAPL", "Space Exploration", "SPCX", "SpaceX"):
        assert r.resolve(query)["status"] == "resolved"
    assert r.resolve("Alphabet")["status"] == "ambiguous"
    a = r.resolve("FB", date(2022, 1, 10))["instrument"]
    b = r.resolve("META", date(2022, 1, 10))["instrument"]
    assert a["instrument_id"] == b["instrument_id"]
    assert r.resolve("SPCX")["instrument"]["listing_date"] == "2026-06-12"
    assert r.resolve("unknown entity")["status"] == "not_found"
    r.enrich_figi(
        "QQQ",
        json.loads(Path("tests/fixtures/figi_qqq.json").read_text())["body"],
        datetime.now(UTC),
    )
    assert r.resolve("QQQ")["instrument"]["instrument_type"] == "ETF"


def test_ticker_reuse_does_not_overwrite_old_issuer(service):
    first = service.resolve_instrument("AAPL")["data"]["instrument"]["instrument_id"]
    service.resolver.seed_sec(
        {"data": [[999999999, "Synthetic reused ticker issuer", "AAPL", "Nasdaq"]]},
        datetime.now(UTC),
    )
    result = service.resolve_instrument("AAPL")["data"]
    assert result["status"] == "ambiguous"
    assert len(result["candidates"]) == 2
    assert first in {r["instrument_id"] for r in result["candidates"]}
