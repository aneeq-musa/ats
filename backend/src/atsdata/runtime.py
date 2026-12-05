"""Composition root; all concrete dependencies are selected here."""

import json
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
    private = Path("config/private_registry.json")
    if private.exists():
        resolver.seed_private(json.loads(private.read_text())["entries"])
    calendar = ExchangeCalendar()
    registry: dict = {}
    registry_at = None

    def enrich(query, auto_hydrate=True):
        nonlocal registry, registry_at
        # A company-name miss is searched against the official registry, never guessed.
        if not registry or (
            registry_at and (datetime.now(UTC) - registry_at).total_seconds() > 86400
        ):
            registry = transport(
                "sec_edgar", "GET", "https://www.sec.gov/files/company_tickers_exchange.json"
            )
            registry_at = datetime.now(UTC)
        rows = [
            r
            for r in registry["data"]
            if query.upper() == r[2].upper()
            or query.lower() in r[1].lower()
            or (query.isdigit() and str(r[0]) == query.lstrip("0"))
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
            resolver.seed_sec({"data": rows}, registry_at)
        symbol = alias or (rows[0][2] if len(rows) == 1 else query.upper())
        id_type = (
            "ID_BB_GLOBAL"
            if query.upper().startswith("BBG")
            else "ID_ISIN"
            if len(query) == 12 and query[:2].isalpha() and query[-1].isdigit()
            else "TICKER"
        )
        if len(rows) <= 1 and ((symbol.isalnum() and len(symbol) <= 10) or id_type != "TICKER"):
            job = {"idType": id_type, "idValue": query if id_type != "TICKER" else symbol}
            if id_type != "ID_BB_GLOBAL":
                job["exchCode"] = "US"
            mapped = transport(
                "openfigi", "POST", "https://api.openfigi.com/v3/mapping", json=[job]
            )
            mapped_rows = mapped[0].get("data", []) if mapped else []
            if mapped_rows:
                symbol = mapped_rows[0]["ticker"]
                issuer = [r for r in registry["data"] if r[2] == symbol]
                if issuer:
                    resolver.seed_sec({"data": issuer}, registry_at)
                resolver.enrich_figi(symbol, mapped, datetime.now(UTC))
                candidates = resolver.repository.search(symbol)
                if len(candidates) != 1:
                    return
                current = candidates[0]
                if id_type == "ID_ISIN":
                    from atsdata.domain.models import Identifier

                    resolver.repository.save(
                        current,
                        [
                            Identifier(
                                instrument_id=current.instrument_id,
                                id_type="ISIN",
                                id_value=query,
                                source="openfigi",
                            )
                        ],
                    )
                from atsdata.domain.models import SymbolNotCovered

                try:
                    asset = transport(
                        "alpaca", "GET", f"https://paper-api.alpaca.markets/v2/assets/{symbol}"
                    )
                    current.primary_exchange = {
                        "NASDAQ": "XNAS",
                        "NYSE": "XNYS",
                        "ARCA": "ARCX",
                        "AMEX": "XASE",
                        "BATS": "BATS",
                        "IEX": "IEXG",
                    }.get(asset["exchange"], asset["exchange"])
                    current.reference_provenance = [
                        p for p in current.reference_provenance if p["provider"] != "alpaca"
                    ]
                    current.reference_provenance.append(
                        {
                            "provider": "alpaca",
                            "fetched_at": datetime.now(UTC).isoformat(),
                            "fields": ["primary_exchange"],
                        }
                    )
                except SymbolNotCovered:
                    pass
                if os.environ.get("FMP_API_KEY"):
                    from atsdata.providers.fmp import FMPReference

                    profile = FMPReference(transport, config["providers"]["fmp"]).profile(symbol)
                    if profile and profile.get("ipoDate"):
                        from datetime import date

                        current.listing_date = date.fromisoformat(profile["ipoDate"])
                        current.instrument_type = (
                            "ETF" if profile.get("isEtf") else current.instrument_type
                        )
                        observed = datetime.now(UTC).isoformat()
                        context = {
                            k: profile.get(v)
                            for k, v in {
                                "country": "country",
                                "currency": "currency",
                                "sector": "sector",
                                "industry": "industry",
                                "description": "description",
                                "website": "website",
                                "logo_url": "image",
                            }.items()
                        }
                        context["taxonomy"] = "FMP"
                        for key, value in context.items():
                            setattr(current, key, value)
                        current.context_history.append(
                            {"available_at": observed, "provider": "fmp", "fields": context}
                        )
                        current.reference_provenance = [
                            p for p in current.reference_provenance if p["provider"] != "fmp"
                        ]
                        current.reference_provenance.append(
                            {
                                "provider": "fmp",
                                "fetched_at": datetime.now(UTC).isoformat(),
                                "fields": ["listing_date", "instrument_type"],
                            }
                        )
                resolver.repository.save(current, [])
        resolver.apply_reference_events(events)
        resolved = resolver.resolve(query)
        if auto_hydrate and resolved["status"] == "resolved":
            sid = resolved["instrument"]["instrument_id"]
            PostgresQueue().enqueue("hydrate", 2, "first-mention:" + sid, {"instrument": sid})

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
