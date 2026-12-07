from datetime import UTC, datetime, timedelta

from atsdata.domain.models import Bar, Feed


class MinuteAggregator:
    """All-print live aggregate, explicitly provisional until historical reconciliation."""

    def __init__(self, calendar, grace_seconds=2):
        self.calendar = calendar
        self.grace = timedelta(seconds=grace_seconds)
        self.open: dict[tuple, dict] = {}
        self.last_emit: dict[tuple, datetime] = {}

    def trade(self, tick, calendar=None):
        ts = datetime.fromisoformat(tick["ts"])
        minute = ts.replace(second=0, microsecond=0)
        from zoneinfo import ZoneInfo

        day = ts.astimezone(ZoneInfo("America/New_York")).date()
        bounds = (calendar or self.calendar).bounds(day)
        if not bounds or not bounds.start <= ts < bounds.end:
            return None
        key = (tick["instrument_id"], minute)
        self.open.setdefault(key, {})[tick["trade_id"]] = tick
        return key

    def cancel(self, key, trade_id):
        if key in self.open:
            self.open[key].pop(trade_id, None)

    def bar(self, key):
        trades = sorted(self.open[key].values(), key=lambda t: t["ts"])
        if not trades:
            return None
        from zoneinfo import ZoneInfo

        ts = key[1]
        volume = sum(t["size"] for t in trades)
        return Bar(
            instrument_id=key[0],
            timeframe="1m",
            ts=ts,
            session_date=ts.astimezone(ZoneInfo("America/New_York")).date(),
            open=trades[0]["price"],
            high=max(t["price"] for t in trades),
            low=min(t["price"] for t in trades),
            close=trades[-1]["price"],
            volume=volume,
            vwap=sum(t["price"] * t["size"] for t in trades) / volume if volume else None,
            trade_count=len(trades),
            feed=Feed.IEX,
            source="alpaca",
            source_kind="LIVE_AGG",
            available_at=datetime.now(UTC),
            event_time=ts,
            flags=["PROVISIONAL_ALL_PRINTS"],
        )

    def ready(self, now):
        ready = []
        for key in list(self.open):
            if now >= key[1] + timedelta(minutes=1) + self.grace:
                bar = self.bar(key)
                if bar:
                    ready.append(bar)
                del self.open[key]
                self.last_emit.pop(key, None)
        return ready

    def in_progress(self, key, now):
        if key in self.last_emit and (now - self.last_emit[key]).total_seconds() < 1:
            return None
        self.last_emit[key] = now
        return self.bar(key)
