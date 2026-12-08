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
        if url.endswith("/trades") or url.endswith("/quotes"):
            name = "alpaca_trades" if url.endswith("/trades") else "alpaca_quotes"
            return json.loads(Path("tests/fixtures/" + name + ".json").read_text())["body"]
        if provider == "tiingo":
            return json.loads(Path("tests/fixtures/tiingo_daily.json").read_text())["body"]
        raise AssertionError("Unexpected recorded request")


@pytest.fixture
def service(tmp_path):
    migrate()
    with connect() as c:
        db_name = c.execute("SELECT current_database() AS name").fetchone()["name"]
        if not db_name.endswith("_test"):
            raise RuntimeError(
                f"Refusing to run this fixture's TRUNCATE against database {db_name!r}: it does not "
                "look like an isolated test database (expected a name ending in '_test'). This fixture "
                "wipes instruments, coverage, jobs and records; run tests via 'docker compose --profile "
                "test run --rm test', or otherwise point DATABASE_URL at a *_test database, not the live stack."
            )
        c.execute(
            "TRUNCATE instruments,instrument_identifier,data_coverage,bar_files,jobs,records,quarantine,live_subscriptions,live_quotes,tick_windows,consumer_usage,audit,dataset_fetches CASCADE"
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
    resolver.seed_private(json.loads(Path("config/private_registry.json").read_text())["entries"])
    config = yaml.safe_load(Path("config/providers.yaml").read_text())
    calendar = ExchangeCalendar()
    transport = RecordedTransport()
    result = DataService(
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

    result.halts = yaml.safe_load(Path("config/halts.yaml").read_text())["halts"]
    from atsdata.domain.ticks import canonical_tick
    from atsdata.providers.ticks import AlpacaTicks
    from atsdata.stores.postgres.live import LiveState
    from atsdata.stores.tick_cache import TickCache

    result.dataset_config = yaml.safe_load(Path("config/datasets.yaml").read_text())
    result.ticks = AlpacaTicks(transport)
    result.tick_cache = TickCache(str(tmp_path))
    result.live = LiveState()
    result.quote_fetch = lambda i: canonical_tick(
        json.loads(Path("tests/fixtures/alpaca_quote_latest.json").read_text())["body"]["quote"],
        "quotes",
        i["instrument_id"],
    )
    return result
