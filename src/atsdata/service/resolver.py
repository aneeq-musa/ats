from datetime import date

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
            sid = existing[0].instrument_id if existing else str(ULID())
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
            ids = [
                Identifier(instrument_id=sid, id_type=t, id_value=v, source="sec_edgar")
                for t, v in [("TICKER", ticker), ("CIK", str(cik)), ("VENDOR:alpaca", ticker)]
            ]
            self.repository.save(instrument, ids)

    def resolve(self, query: str, as_of: date | None = None):
        candidates = self.repository.search(query, as_of)
        if not candidates:
            return {"status": "not_found", "candidates": [], "instrument": None}
        if len(candidates) > 1:
            return {
                "status": "ambiguous",
                "candidates": [i.model_dump(mode="json") for i in candidates],
                "instrument": None,
            }
        i = candidates[0]
        return {
            "status": "private_company" if i.status == "PRIVATE" else "resolved",
            "candidates": [i.model_dump(mode="json")],
            "instrument": i.model_dump(mode="json"),
        }

    def enrich_figi(self, symbol: str, payload: list, fetched_at):
        data = payload[0].get("data", []) if payload else []
        if not data:
            return
        row = data[0]
        found = self.repository.search(symbol)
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
        self.repository.save(i, ids)

    def apply_reference_events(self, events: dict):
        for symbol, event in events.items():
            found = self.repository.search(symbol)
            if not found:
                continue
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
            # Time-effective suspension is evaluated by the query layer; retain event evidence.
            self.repository.save(i, ids)
