from datetime import UTC, datetime, timedelta

from atsdata.domain.models import HistoryNotAvailable
from atsdata.domain.ticks import canonical_tick


class AlpacaTicks:
    id = "alpaca"
    feed = "SIP"

    def __init__(self, transport):
        self.transport = transport

    def fetch(self, symbol, instrument_id, kind, start, end, limit=1000, page_token=None):
        if kind not in ("trades", "quotes"):
            raise ValueError("kind must be trades or quotes")
        if end > datetime.now(UTC) - timedelta(minutes=15):
            raise HistoryNotAvailable("Free SIP recency boundary")
        params = dict(
            start=start.isoformat(), end=end.isoformat(), feed="sip", limit=min(limit, 10000)
        )
        if page_token:
            params["page_token"] = page_token
        body = self.transport(
            self.id, "GET", f"https://data.alpaca.markets/v2/stocks/{symbol}/{kind}", params=params
        )
        rows = [
            canonical_tick(raw, kind, instrument_id, "SIP")
            for raw in body.get(kind, [])
            if start <= datetime.fromisoformat(raw["t"].replace("Z", "+00:00")) < end
        ]
        return rows, body.get("next_page_token")
