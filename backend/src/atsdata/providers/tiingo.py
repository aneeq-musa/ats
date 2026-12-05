from datetime import date

from atsdata.domain.models import Bar, Feed, HistoryNotAvailable


class TiingoBars:
    id = "tiingo"
    feed = "UNKNOWN"

    def __init__(self, transport, calendar, metadata):
        self.transport = transport
        self.calendar = calendar
        self.metadata = metadata

    def limits(self):
        return self.metadata

    def fetch_bars(self, symbol, instrument_id, timeframe, start, end):
        if timeframe != "1d":
            raise HistoryNotAvailable("Only measured EOD capability is enabled")
        data = self.transport(
            self.id,
            "GET",
            f"https://api.tiingo.com/tiingo/daily/{symbol.lower()}/prices",
            params={"startDate": start.date().isoformat(), "endDate": end.date().isoformat()},
        )
        rows = []
        for r in data:
            day = date.fromisoformat(r["date"][:10])
            session = self.calendar.bounds(day)
            if not session or not start <= session.start < end:
                continue
            rows.append(
                Bar(
                    instrument_id=instrument_id,
                    timeframe="1d",
                    ts=session.start,
                    session_date=day,
                    open=r["open"],
                    high=r["high"],
                    low=r["low"],
                    close=r["close"],
                    volume=r["volume"],
                    feed=Feed.UNKNOWN,
                    source=self.id,
                    volume_scope="UNKNOWN",
                    event_time=session.start,
                    available_at=session.end,
                )
            )
        return rows
