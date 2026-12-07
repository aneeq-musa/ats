from datetime import UTC, date, datetime

from ulid import ULID

from atsdata.domain.models import Identifier, Instrument
from atsdata.ports.interfaces import InstrumentRepository


class Resolver:
    def __init__(self, repository: InstrumentRepository):
        self.repository = repository

    def seed_sec(self, payload: dict, fetched_at):
        exchanges = {"Nasdaq": "XNAS", "NYSE": "XNYS", "CBOE": "XCBO", "TXSE": "TXSE"}
        for cik, name, ticker, exchange in payload["data"]:
            if exchange not in exchanges:
                continue
            existing = self.repository.search(ticker)
            matching = [i for i in existing if i.cik == str(cik)]
            sid = matching[0].instrument_id if matching else str(ULID())
            instrument = Instrument(
                instrument_id=sid,
                issuer_id=f"CIK:{cik}",
                ticker=ticker,
                name=name,
                primary_exchange=exchanges[exchange],
                cik=str(cik),
                source="sec_edgar",
                fetched_at=fetched_at,
            )
            if matching:
                previous = matching[0].model_dump()
                previous.update(
                    instrument.model_dump(
                        exclude={
                            "context_history",
                            "reference_provenance",
                            "listing_date",
                            "regular_way_date",
                            "status_history",
                            "country",
                            "currency",
                            "sector",
                            "industry",
                            "taxonomy",
                            "description",
                            "website",
                            "logo_url",
                        }
                    )
                )
                instrument = Instrument.model_validate(previous)
            ids = [
                Identifier(instrument_id=sid, id_type=t, id_value=v, source="sec_edgar")
                for t, v in [("TICKER", ticker), ("CIK", str(cik)), ("VENDOR:alpaca", ticker)]
            ]
            self.repository.save(instrument, ids)

    def resolve(self, query: str, as_of: date | datetime | None = None):
        day = as_of.date() if isinstance(as_of, datetime) else as_of
        cutoff = (
            as_of
            if isinstance(as_of, datetime)
            else datetime.combine(day, datetime.max.time(), UTC)
            if day
            else datetime.now(UTC)
        )
        candidates = self.repository.search(query, day)
        if not candidates and query.isdigit() and len(query) <= 10:
            candidates = self.repository.search(str(int(query)), day)

        def public(instrument):
            return instrument.model_dump(mode="json", exclude={"context_history"})

        filtered = []
        for i in candidates:
            if i.status == "PRIVATE" and i.private_available_at and i.private_available_at > cutoff:
                continue
            if as_of:
                histories = [
                    h
                    for h in i.context_history
                    if datetime.fromisoformat(h["available_at"].replace("Z", "+00:00")) <= cutoff
                ]
                fields = {
                    k: None
                    for k in (
                        "country",
                        "currency",
                        "sector",
                        "industry",
                        "taxonomy",
                        "description",
                        "website",
                        "logo_url",
                    )
                }
                if histories:
                    fields.update(max(histories, key=lambda h: h["available_at"])["fields"])
                i = i.model_copy(update={**fields, "context_history": histories})
            known_events = [
                e
                for e in i.status_history
                if not e.get("available_at")
                or datetime.fromisoformat(e["available_at"].replace("Z", "+00:00")) <= cutoff
            ]
            for event in sorted(known_events, key=lambda e: e["effective_from"]):
                if date.fromisoformat(event["effective_from"]) <= (day or date.today()):
                    i = i.model_copy(update={"status": event["status"]})
            i = i.model_copy(update={"status_history": known_events})
            filtered.append(i)
        if not filtered:
            return {"status": "not_found", "candidates": [], "instrument": None}
        if len(filtered) > 1:
            return {
                "status": "ambiguous",
                "candidates": [dict(public(i), match_confidence=0.8) for i in filtered],
                "instrument": None,
            }
        i = filtered[0]
        if i.status == "PRIVATE" and (
            not i.private_valid_until or i.private_valid_until < datetime.now(UTC)
        ):
            return {
                "status": "reference_stale",
                "candidates": [public(i)],
                "instrument": None,
            }
        return {
            "status": "private_company" if i.status == "PRIVATE" else "resolved",
            "candidates": [dict(public(i), match_confidence=1.0)],
            "instrument": public(i),
        }

    def enrich_figi(self, symbol: str, payload: list, fetched_at):
        data = payload[0].get("data", []) if payload else []
        if not data:
            return
        row = data[0]
        found = self.repository.search(symbol)
        if len(found) > 1:
            return
        sid = found[0].instrument_id if found else str(ULID())
        if found:
            i = found[0]
        else:
            i = Instrument(
                instrument_id=sid,
                issuer_id=row.get("shareClassFIGI", sid),
                ticker=symbol,
                name=row["name"],
                primary_exchange="UNKNOWN",
                source="openfigi",
                fetched_at=fetched_at,
            )
        i.instrument_type = "ETF" if row.get("securityType") == "ETP" else "COMMON_STOCK"
        ids = [
            Identifier(instrument_id=sid, id_type=t, id_value=v, source="openfigi")
            for t, v in [
                ("FIGI", row.get("shareClassFIGI", row["figi"])),
                ("TICKER", symbol),
                ("VENDOR:alpaca", symbol),
            ]
        ]
        if row.get("figi") and row.get("shareClassFIGI") != row["figi"]:
            ids.append(
                Identifier(
                    instrument_id=sid, id_type="FIGI", id_value=row["figi"], source="openfigi"
                )
            )
        if i.source != "openfigi":
            i.reference_provenance = [
                p for p in i.reference_provenance if p["provider"] != "openfigi"
            ]
            i.reference_provenance.append(
                {
                    "provider": "openfigi",
                    "fetched_at": fetched_at.isoformat(),
                    "fields": ["FIGI", "instrument_type"],
                }
            )
        self.repository.save(i, ids)

    def apply_reference_events(self, events: dict):
        for symbol, event in events.items():
            found = self.repository.search(symbol)
            if not found:
                historical = event.get("historical_reference")
                if not historical:
                    continue
                i = Instrument(
                    instrument_id=str(ULID()),
                    issuer_id="CIK:" + historical["cik"],
                    ticker=symbol,
                    source="sec_edgar",
                    source_ref=event["source"],
                    fetched_at=datetime.now(UTC),
                    **historical,
                )
            else:
                i = found[0]
            for field in ("listing_date", "regular_way_date"):
                if event.get(field):
                    setattr(i, field, date.fromisoformat(event[field]))
            ids = []
            if event.get("previous_ticker"):
                ids.append(
                    Identifier(
                        instrument_id=i.instrument_id,
                        id_type="TICKER",
                        id_value=event["previous_ticker"],
                        valid_to=date.fromisoformat(event["changed_on"]),
                        source=event["source"],
                    )
                )
            if event.get("alias"):
                ids.append(
                    Identifier(
                        instrument_id=i.instrument_id,
                        id_type="NAME",
                        id_value=event["alias"],
                        source=event["source"],
                    )
                )
            if event.get("suspended_from"):
                status_event = {
                    "effective_from": event["suspended_from"],
                    "status": "SUSPENDED",
                    "source": event["source"],
                }
                if status_event not in i.status_history:
                    i.status_history.append(status_event)
            # Time-effective suspension is evaluated by the query layer; retain event evidence.
            self.repository.save(i, ids)

    def seed_private(self, entries):
        for entry in entries:
            until = datetime.fromisoformat(entry["valid_until"])
            if until < datetime.now(UTC):
                continue
            previous = self.repository.search(entry["name"])
            sid = previous[0].instrument_id if previous else str(ULID())
            instrument = Instrument(
                instrument_id=sid,
                issuer_id=sid,
                ticker=None,
                name=entry["name"],
                primary_exchange="UNLISTED",
                instrument_type="OTHER",
                status="PRIVATE",
                source=entry["source"],
                source_ref=entry["source_ref"],
                fetched_at=datetime.fromisoformat(entry["verified_at"]),
                private_valid_until=until,
                private_available_at=datetime.fromisoformat(entry["filing_acceptance"]),
            )
            aliases = [entry["name"], *entry.get("aliases", [])]
            self.repository.save(
                instrument,
                [
                    Identifier(
                        instrument_id=sid, id_type="NAME", id_value=name, source=entry["source"]
                    )
                    for name in aliases
                ],
            )
