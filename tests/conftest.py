import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from atsdata.providers.alpaca import AlpacaActions, AlpacaBars
from atsdata.providers.calendar import ExchangeCalendar
from atsdata.service.data import DataService
from atsdata.service.resolver import Resolver
from atsdata.stores.bars_parquet import ParquetStore
from atsdata.stores.postgres.db import connect, migrate
from atsdata.stores.postgres.instruments import Instruments
from atsdata.stores.postgres.ledger import Ledger
from atsdata.stores.postgres.locks import singleflight
from atsdata.stores.postgres.queue import PostgresQueue
from atsdata.stores.postgres.records import Records


class RecordedTransport:
    def __init__(self):
        self.calls = 0

    def __call__(self, provider, method, url, params=None, **kwargs):
        self.calls += 1
        p = params or {}
        if url.endswith("/bars"):
            symbol = p["symbols"]
            tf = p["timeframe"]
            candidates = sorted(Path("tests/fixtures").glob(f"bars_{symbol}_*_{tf}.json"))
            if symbol == "AAPL" and tf == "1Day":
                candidates = [Path("tests/fixtures/bars_AAPL_full_1Day.json")]
            rows = []
            for file in candidates:
                body = json.loads(file.read_text())["body"]
                rows.extend(body["bars"].get(symbol, []))
            unique = {r["t"]: r for r in rows}
            return {"bars": {symbol: list(unique.values())}, "next_page_token": None}
        if "corporate-actions" in url:
            symbol = p["symbols"]
            combined = {}
            for file in Path("tests/fixtures").glob(f"actions_{symbol}_*.json"):
                for kind, rows in json.loads(file.read_text())["body"]["corporate_actions"].items():
                    combined.setdefault(kind, []).extend(rows)
            return {"corporate_actions": combined, "next_page_token": None}
        raise AssertionError("Unexpected recorded request")


@pytest.fixture
def service(tmp_path):
    migrate()
    with connect() as c:
        c.execute(
            "TRUNCATE instruments,instrument_identifier,data_coverage,bar_files,jobs,records,quarantine CASCADE"
        )
    resolver = Resolver(Instruments())
    registry = json.loads(Path("tests/fixtures/sec_tickers.json").read_text())["body"]
    registry["data"] = [
        r
        for r in registry["data"]
        if r[2] in ("AAPL", "META", "SPCX", "GE", "GEHC", "COST", "SPY", "BBBY", "GOOG", "GOOGL")
    ]
    resolver.seed_sec(registry, datetime.now(UTC))
    for symbol in ("SPY", "QQQ"):
        resolver.enrich_figi(
            symbol,
            json.loads(Path(f"tests/fixtures/figi_{symbol.lower()}.json").read_text())["body"],
            datetime.now(UTC),
        )
    resolver.apply_reference_events(
        yaml.safe_load(Path("config/reference_events.yaml").read_text())["events"]
    )
    config = yaml.safe_load(Path("config/providers.yaml").read_text())
    calendar = ExchangeCalendar()
    transport = RecordedTransport()
    return DataService(
        resolver,
        calendar,
        Ledger(),
        ParquetStore(str(tmp_path)),
        PostgresQueue(),
        Records(),
        AlpacaBars(transport, calendar, config["providers"]["alpaca"]["limits"]),
        AlpacaActions(transport),
        config,
        transport,
        singleflight=singleflight,
    )
