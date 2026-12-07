"""Composition root; all concrete dependencies are selected here."""

import os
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


def repository_root():
    """Where `.env` and `data/` live: beside docker-compose.yml, one level above backend/."""
    here = Path.cwd()
    return here.parent if (here.parent / "docker-compose.yml").exists() else here


def load_environment():
    root = repository_root()
    path = root / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    if root != Path.cwd():
        # Run from backend/: keep using the repository's data folder, not one inside backend/.
        os.environ["PARQUET_ROOT"] = str(root / os.environ.get("PARQUET_ROOT", "data/parquet"))


def create_service(priority=1):
    load_environment()
    from atsdata.observability.logging import configure

    configure()
    config = yaml.safe_load(Path("config/providers.yaml").read_text())
    control = ProviderControl(config, os.environ.get("ENV", "dev"))
    migrate()
    transport = Transport(control, priority)
    resolver = Resolver(Instruments())
    calendar = ExchangeCalendar()
    def enrich(query, auto_hydrate=True):
        # Instrument creation requires the Data Center's reviewed workflow.
        raise ValueError("INSTRUMENT_DISCOVERY_REQUIRES_DATA_CENTER_APPROVAL")

    from atsdata.providers.router import BarsRouter
    from atsdata.providers.tiingo import TiingoBars

    bars = BarsRouter(
        {
            "alpaca": AlpacaBars(transport, calendar, config["providers"]["alpaca"]["limits"]),
            "tiingo": TiingoBars(transport, calendar, config["providers"]["tiingo"]),
        },
        config,
    )
    service: Any = DataService(
        resolver,
        calendar,
        Ledger(),
        ParquetStore(os.environ.get("PARQUET_ROOT", "data/parquet")),
        PostgresQueue(),
        Records(),
        bars,
        AlpacaActions(transport),
        config,
        transport,
        enrich,
        singleflight,
    )

    from atsdata.stores.postgres.provider_mappings import ProviderMappings

    service.provider_mappings = ProviderMappings(config)

    from atsdata.domain.ticks import canonical_tick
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
    from atsdata.providers.ticks import AlpacaTicks
    from atsdata.stores.tick_cache import TickCache

    service.halts = yaml.safe_load(Path("config/halts.yaml").read_text())["halts"]
    service.dataset_config = yaml.safe_load(Path("config/datasets.yaml").read_text())
    service.ticks = AlpacaTicks(transport)
    service.tick_cache = TickCache(
        os.environ.get("PARQUET_ROOT", "data/parquet"),
        service.dataset_config["tick_cache_ttl_days"],
        service.dataset_config["tick_cache_max_gb"],
    )
    from atsdata.observability.ops import observe

    service.observer = observe
    return service
