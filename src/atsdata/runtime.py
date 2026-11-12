"""Composition root; all concrete dependencies are selected here."""

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from atsdata.providers.alpaca import AlpacaActions, AlpacaBars
from atsdata.providers.calendar import ExchangeCalendar
from atsdata.service.data import DataService
from atsdata.service.resolver import Resolver
from atsdata.service.transport import Transport
from atsdata.stores.bars_parquet import ParquetStore
from atsdata.stores.postgres.control import ProviderControl
from atsdata.stores.postgres.db import migrate
from atsdata.stores.postgres.instruments import Instruments
from atsdata.stores.postgres.ledger import Ledger
from atsdata.stores.postgres.locks import singleflight
from atsdata.stores.postgres.queue import PostgresQueue
from atsdata.stores.postgres.records import Records


def load_environment():
    path = Path(".env")
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def create_service(priority=1):
    load_environment()
    config = yaml.safe_load(Path("config/providers.yaml").read_text())
    control = ProviderControl(config, os.environ.get("ENV", "dev"))
    migrate()
    transport = Transport(control, priority)
    resolver = Resolver(Instruments())
    calendar = ExchangeCalendar()
    registry: dict = {}

    def enrich(query):
        nonlocal registry
        # A company-name miss is searched against the official registry, never guessed.
        if not registry:
            registry = transport(
                "sec_edgar", "GET", "https://www.sec.gov/files/company_tickers_exchange.json"
            )
        rows = [
            r
            for r in registry["data"]
            if query.upper() == r[2].upper() or query.lower() in r[1].lower()
        ]
        events = yaml.safe_load(Path("config/reference_events.yaml").read_text())["events"]
        alias = next(
            (
                symbol
                for symbol, e in events.items()
                if e.get("alias", "").lower() == query.lower()
                or e.get("previous_ticker", "").lower() == query.lower()
            ),
            None,
        )
        if alias:
            rows = [r for r in registry["data"] if r[2] == alias]
        if rows:
            resolver.seed_sec({"data": rows}, datetime.now(UTC))
        symbol = alias or (rows[0][2] if len(rows) == 1 else query.upper())
        if len(rows) <= 1 and symbol.isalnum() and len(symbol) <= 10:
            mapped = transport(
                "openfigi",
                "POST",
                "https://api.openfigi.com/v3/mapping",
                json=[{"idType": "TICKER", "idValue": symbol, "exchCode": "US"}],
            )
            resolver.enrich_figi(symbol, mapped, datetime.now(UTC))
        resolver.apply_reference_events(events)

    service: Any = DataService(
        resolver,
        calendar,
        Ledger(),
        ParquetStore(os.environ.get("PARQUET_ROOT", "data/parquet")),
        PostgresQueue(),
        Records(),
        AlpacaBars(transport, calendar, config["providers"]["alpaca"]["limits"]),
        AlpacaActions(transport),
        config,
        transport,
        enrich,
        singleflight,
    )

    from atsdata.providers.alpaca_stream import canonical_tick
    from atsdata.stores.postgres.live import LiveState

    service.live = LiveState()

    def quote_fetch(i):
        body = transport(
            "alpaca",
            "GET",
            f"https://data.alpaca.markets/v2/stocks/{i['ticker']}/quotes/latest",
            params={"feed": "iex"},
        )
        return canonical_tick(body["quote"], "quotes", i["instrument_id"])

    service.quote_fetch = quote_fetch
    return service
