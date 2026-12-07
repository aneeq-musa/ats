from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from atsdata.providers.content import AlpacaNews, Finnhub, Marketaux
from atsdata.providers.sec_edgar import Edgar


def ingest(service, instrument, dataset, start=None, end=None):
    i, _ = service.instrument(instrument)
    from atsdata.planner.windows import parse_time
    from atsdata.service.provider_identity import provider_identifier

    start = parse_time(start, i["timezone"]) if start else datetime.now(UTC) - timedelta(days=7)
    end = parse_time(end, i["timezone"]) if end else datetime.now(UTC) - timedelta(minutes=20)
    if dataset in ("fundamentals", "earnings") and i["instrument_type"] == "ETF":
        return
    if dataset in ("fundamentals", "earnings"):
        edgar = Edgar(
            service.transport, yaml.safe_load(Path("config/concepts.yaml").read_text())["concepts"]
        )
        cik = provider_identifier(service, i, "sec_edgar", "CIK")
        if cik:
            facts, filings, unjoined, unmapped = edgar.fundamentals(cik)
            service.records.save(i["instrument_id"], "fundamentals", "sec_edgar", facts)
            service.records.save(
                i["instrument_id"], "earnings", "sec_edgar", edgar.earnings(filings)
            )
            suspensions, unparsed = edgar.delistings(i["cik"], filings)
            service.records.save(i["instrument_id"], "corp_actions", "sec_edgar", suspensions)
            if suspensions:
                instrument_model = service.resolver.repository.search(i["instrument_id"])[0]
                for action in suspensions:
                    event = {
                        "effective_from": action["ex_date"],
                        "status": "SUSPENDED",
                        "source": "sec_edgar",
                        "available_at": action["available_at"],
                        "source_ref": action["source_ref"],
                    }
                    if event not in instrument_model.status_history:
                        instrument_model.status_history.append(event)
                service.resolver.repository.save(instrument_model, [])
            for filing in unparsed:
                service.records.quarantine(
                    "listing_status",
                    i["instrument_id"],
                    "sec_edgar",
                    filing,
                    "ITEM_3_01_REVIEW_REQUIRED",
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
                Finnhub(service.transport).earnings(provider_identifier(service, i, "finnhub"), start, end + timedelta(days=30)),
            )
    if dataset in ("news", "sentiment"):
        if dataset == "news":
            for adapter in (AlpacaNews(service.transport), Finnhub(service.transport)):
                service.records.save(
                    i["instrument_id"], "news", adapter.id, adapter.news(provider_identifier(service, i, adapter.id), start, end)
                )
        news, scores = Marketaux(service.transport).fetch(provider_identifier(service, i, "marketaux"), start, end)
        service.records.save(i["instrument_id"], "news", "marketaux", news)
        service.records.save(i["instrument_id"], "sentiment", "marketaux", scores)

    providers = {
        "fundamentals": ["sec_edgar"],
        "earnings": ["sec_edgar", "finnhub"],
        "news": ["alpaca", "finnhub", "marketaux"],
        "sentiment": ["marketaux"],
    }[dataset]
    stored = service.records.read(i["instrument_id"], dataset)
    service.records.mark_fetch(
        i["instrument_id"],
        dataset,
        datetime(1900, 1, 1, tzinfo=UTC) if dataset in ("fundamentals", "earnings") else start,
        end,
        providers,
        len(stored),
        "LIMITED" if dataset in ("news", "sentiment", "earnings") else "COMPLETE",
    )


def refresh(service, kind, symbols):
    now = datetime.now(UTC)
    for symbol in symbols:
        i, _ = service.instrument(symbol)
        if not i:
            continue
        if kind == "refresh_news":
            service.queue.enqueue(
                "content",
                3,
                f"news:{symbol}:{now.date()}:{now.hour}",
                {"instrument": i["instrument_id"], "dataset": "news"},
            )
        elif kind == "refresh_daily":
            start = (now - timedelta(days=7)).date().isoformat()
            eligible = [
                s
                for s in service.calendar.sessions((now - timedelta(days=14)).date(), now.date())
                if s.end <= now - timedelta(minutes=20)
            ]
            end = eligible[-1].end.isoformat() if eligible else now.date().isoformat()
            service.queue.enqueue(
                "daily",
                3,
                f"daily:{symbol}:{end}",
                {"instrument": i["instrument_id"], "start": start, "end": end},
            )
            service.queue.enqueue(
                "actions",
                3,
                f"actions:{symbol}:{end}",
                {"instrument": i["instrument_id"], "start": "2016-01-04", "end": end},
            )
            closed = [
                s
                for s in service.calendar.sessions((now - timedelta(days=7)).date(), now.date())
                if s.end < now - timedelta(minutes=20)
            ]
            has_iex = any(row['feed']=='IEX' and row['timeframe']=='1m'
                          for row in service.store.oldest_bars(i['instrument_id']))
            if closed and has_iex:
                session = closed[-1]
                service.queue.enqueue(
                    "reconcile",
                    3,
                    f"reconcile:{symbol}:{session.start.date()}",
                    {
                        "instrument": i["instrument_id"],
                        "start": session.start.isoformat(),
                        "end": session.end.isoformat(),
                        "feed": "IEX",
                    },
                )
            if i["instrument_type"] != "ETF":
                service.queue.enqueue(
                    "content",
                    3,
                    f"filings:{symbol}:{end}",
                    {"instrument": i["instrument_id"], "dataset": "fundamentals"},
                )
        elif kind == "refresh_reference":
            from atsdata.workers.asset_reference import refresh_asset_reference
            refresh_asset_reference(service,i['instrument_id'])
