from datetime import UTC, date, datetime, timedelta
from typing import Callable

from atsdata.domain.models import Bar, Feed, HistoryNotAvailable, TimeRange


class AlpacaBars:
    id = "alpaca"
    feed = "SIP"

    def __init__(self, transport: Callable, calendar, limits: dict):
        self.transport = transport
        self.calendar = calendar
        self._limits = limits

    def for_feed(self, feed):
        if feed not in ("SIP", "IEX"):
            raise ValueError("FEED_UNAVAILABLE")
        adapter = AlpacaBars(self.transport, self.calendar, self._limits)
        adapter.feed = feed
        return adapter

    def limits(self):
        return {
            **self._limits,
            "history_start": "2016-01-04",
            "feed": self.feed,
            "license_class": "PERSONAL",
            "cost_model": "free",
            "verified_on": "2026-11-12",
        }

    def fetch_bars(
        self, symbol: str, instrument_id: str, timeframe: str, start: datetime, end: datetime
    ) -> list[Bar]:
        if timeframe not in ("1m", "1d"):
            raise ValueError("only canonical bars may be fetched")
        if start.date() < date(2016, 1, 4):
            raise HistoryNotAvailable()
        if self.feed == "SIP" and end > datetime.now(UTC) - timedelta(
            minutes=self._limits["min_delay_minutes"]
        ):
            raise HistoryNotAvailable("SIP history must end at least 15 minutes ago")
        from zoneinfo import ZoneInfo

        vendor_start = (
            start.astimezone(ZoneInfo("America/New_York"))
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .astimezone(UTC)
            if timeframe == "1d"
            else start
        )
        params = dict(
            symbols=symbol,
            timeframe="1Min" if timeframe == "1m" else "1Day",
            start=vendor_start.isoformat(),
            end=end.isoformat(),
            feed=self.feed.lower(),
            adjustment="raw",
            limit=self._limits["max_bars_per_page"],
            sort="asc",
        )
        rows = []
        seen_tokens = set()
        day_windows = {}
        while True:
            payload = self.transport(
                "alpaca", "GET", "https://data.alpaca.markets/v2/stocks/bars", params=params
            )
            for raw in (payload.get("bars") or {}).get(symbol, []):
                ts = datetime.fromisoformat(raw["t"].replace("Z", "+00:00"))
                day = ts.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York")).date()
                session: TimeRange | None = self.calendar.bounds(day)
                if timeframe == "1d":
                    if session is None:
                        continue
                    ts = session.start
                    session_label = 'REGULAR'
                elif hasattr(self.calendar, 'intraday_sessions'):
                    if day not in day_windows:
                        day_windows[day] = self.calendar.intraday_sessions(day, day + timedelta(days=1))
                    if not any(w.start <= ts < w.end for w in day_windows[day]):
                        continue
                    local = ts.astimezone(ZoneInfo('America/New_York'))
                    if local.hour >= 21:
                        day += timedelta(days=1)
                        session_label = 'OVERNIGHT'
                    elif local.hour < 4:
                        session_label = 'OVERNIGHT'
                    elif session and ts < session.start:
                        session_label = 'PRE'
                    elif session and ts >= session.end:
                        session_label = 'POST'
                    else:
                        session_label = 'REGULAR'
                elif session is None or not session.start <= ts < session.end:
                    continue
                else:
                    session_label = 'REGULAR'
                if not start <= ts < end:
                    continue
                rows.append(
                    Bar(
                        instrument_id=instrument_id,
                        timeframe=timeframe,
                        ts=ts,
                        session_date=day,
                        session=session_label,
                        open=raw["o"],
                        high=raw["h"],
                        low=raw["l"],
                        close=raw["c"],
                        volume=raw["v"],
                        vwap=raw.get("vw"),
                        trade_count=raw.get("n"),
                        feed=Feed(self.feed),
                        source=self.id,
                        volume_scope="ALL_HOURS" if timeframe == "1d" else session_label,
                        event_time=ts,
                        available_at=ts + timedelta(minutes=1)
                        if timeframe == "1m"
                        else session.end,
                    )
                )
            token = payload.get("next_page_token")
            if not token:
                break
            if token in seen_tokens:
                from atsdata.domain.models import MalformedResponse

                raise MalformedResponse("repeated pagination token")
            seen_tokens.add(token)
            params["page_token"] = token
        return rows


class AlpacaActions:
    id = "alpaca"

    def __init__(self, transport):
        self.transport = transport

    def fetch(self, symbol: str, start: date, end: date):
        params = dict(symbols=symbol, start=start.isoformat(), end=end.isoformat(), limit=1000)
        output = []
        seen = set()
        kinds = {
            "forward_splits": "SPLIT",
            "reverse_splits": "REVERSE_SPLIT",
            "cash_dividends": "CASH_DIVIDEND",
            "spin_offs": "SPINOFF",
            "name_changes": "TICKER_CHANGE",
        }
        while True:
            body = self.transport(
                "alpaca", "GET", "https://data.alpaca.markets/v1/corporate-actions", params=params
            )
            for name, kind in kinds.items():
                for raw in (body.get("corporate_actions") or {}).get(name, []):
                    ex = raw.get("ex_date") or raw.get("process_date")
                    if not ex:
                        continue
                    # Vendor does not guarantee creation time. Conservative PIT bound is our first observation.
                    now = datetime.now(UTC).isoformat()
                    output.append(
                        dict(
                            raw,
                            action_type=kind,
                            ex_date=ex,
                            ratio_from=raw.get("old_rate"),
                            ratio_to=raw.get("new_rate"),
                            amount=raw.get("rate"),
                            provider="alpaca",
                            event_time=ex + "T00:00:00+00:00",
                            available_at=now,
                            available_at_quality="OBSERVED",
                            natural_key=raw["id"],
                        )
                    )
            token = body.get("next_page_token")
            if not token:
                return output
            if token in seen:
                raise ValueError("repeated pagination token")
            seen.add(token)
            params["page_token"] = token
