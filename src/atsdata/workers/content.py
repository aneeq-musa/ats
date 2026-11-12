from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from atsdata.providers.content import AlpacaNews, Finnhub, Marketaux
from atsdata.providers.sec_edgar import Edgar


def ingest(service, instrument, dataset):
    i, _ = service.instrument(instrument)
    start = datetime.now(UTC) - timedelta(days=7)
    end = datetime.now(UTC) - timedelta(minutes=20)
    if dataset in ("fundamentals", "earnings") and i["instrument_type"] == "ETF":
        return
    if dataset in ("fundamentals", "earnings"):
        edgar = Edgar(
            service.transport, yaml.safe_load(Path("config/concepts.yaml").read_text())["concepts"]
        )
        if i.get("cik"):
            facts, filings, unjoined, unmapped = edgar.fundamentals(i["cik"])
            service.records.save(i["instrument_id"], "fundamentals", "sec_edgar", facts)
            service.records.save(
                i["instrument_id"], "earnings", "sec_edgar", edgar.earnings(filings)
            )
            # Raw unmapped evidence is retained separately; not exposed as canonical facts.
            now = datetime.now(UTC).isoformat()
            diagnostics = [
                dict(
                    natural_key="mapping",
                    event_time=now,
                    available_at=now,
                    unjoined_count=len(unjoined),
                    unmapped_tag_count=len(unmapped),
                    unmapped=unmapped,
                )
            ]
            service.records.save(i["instrument_id"], "fundamentals_raw", "sec_edgar", diagnostics)
        if dataset == "earnings":
            service.records.save(
                i["instrument_id"],
                "earnings",
                "finnhub",
                Finnhub(service.transport).earnings(i["ticker"], start, end + timedelta(days=30)),
            )
    if dataset in ("news", "sentiment"):
        if dataset == "news":
            for adapter in (AlpacaNews(service.transport), Finnhub(service.transport)):
                service.records.save(
                    i["instrument_id"], "news", adapter.id, adapter.news(i["ticker"], start, end)
                )
        news, scores = Marketaux(service.transport).fetch(i["ticker"], start, end)
        service.records.save(i["instrument_id"], "news", "marketaux", news)
        service.records.save(i["instrument_id"], "sentiment", "marketaux", scores)
