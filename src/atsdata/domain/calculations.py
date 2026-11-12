from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Callable

from atsdata.domain.models import Bar, TimeRange


def subtract(requested: TimeRange, covered: list[TimeRange]) -> list[TimeRange]:
    cursor = requested.start
    missing = []
    for item in sorted(covered, key=lambda r: r.start):
        if item.end <= cursor or item.start >= requested.end:
            continue
        if item.start > cursor:
            missing.append(TimeRange(start=cursor, end=min(item.start, requested.end)))
        cursor = max(cursor, item.end)
    if cursor < requested.end:
        missing.append(TimeRange(start=cursor, end=requested.end))
    return missing


def aggregate(
    rows: list[Bar], timeframe: str, bounds: Callable[[date], TimeRange | None]
) -> list[Bar]:
    if timeframe in ("1m", "1d"):
        return rows
    groups: dict[Any, list[Bar]] = defaultdict(list)
    minutes = {"5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240}
    key: Any
    for row in sorted(rows, key=lambda b: b.ts):
        session = bounds(row.session_date)
        if session is None:
            continue
        if timeframe in minutes:
            bucket = int((row.ts - session.start).total_seconds() // (minutes[timeframe] * 60))
            key = session.start + timedelta(minutes=bucket * minutes[timeframe])
        elif timeframe == "1w":
            key = row.session_date - timedelta(days=row.session_date.weekday())
        elif timeframe == "1M":
            key = row.session_date.replace(day=1)
        else:
            raise ValueError("unsupported timeframe")
        groups[key].append(row)
    output = []
    for key, children in groups.items():
        volume = sum(b.volume for b in children)
        partial = False
        gaps = False
        if timeframe in minutes:
            session = bounds(children[0].session_date)
            assert session is not None
            expected = int(
                (
                    min(key + timedelta(minutes=minutes[timeframe]), session.end) - key
                ).total_seconds()
                / 60
            )
            partial = expected < minutes[timeframe]
            gaps = len(children) < expected
        vwap = (
            sum((b.vwap or 0) * b.volume for b in children) / volume
            if volume and all(b.vwap is not None for b in children)
            else None
        )
        output.append(
            children[0].model_copy(
                update=dict(
                    timeframe=timeframe,
                    ts=key if isinstance(key, datetime) else children[0].ts,
                    open=children[0].open,
                    high=max(b.high for b in children),
                    low=min(b.low for b in children),
                    close=children[-1].close,
                    volume=volume,
                    vwap=vwap,
                    trade_count=sum(b.trade_count or 0 for b in children),
                    is_partial=partial or gaps,
                    has_gaps=gaps,
                )
            )
        )
    return output


def adjust(
    rows: list[Bar],
    actions: list[dict],
    adjustment: str,
    previous_closes: dict[date, float],
    spin_prices: dict[date, float] | None = None,
) -> list[Bar]:
    if adjustment == "RAW":
        return rows
    if adjustment not in ("SPLIT", "SPLIT_DIVIDEND"):
        raise ValueError("unsupported adjustment")
    output = []
    for row in rows:
        price_factor = 1.0
        volume_factor = 1.0
        for action in actions:
            ex = date.fromisoformat(action["ex_date"])
            if row.session_date >= ex:
                continue
            kind = action["action_type"]
            if kind in ("SPLIT", "REVERSE_SPLIT"):
                factor = float(action["ratio_from"]) / float(action["ratio_to"])
                price_factor *= factor
                volume_factor /= factor
            elif adjustment == "SPLIT_DIVIDEND" and kind in ("CASH_DIVIDEND", "SPINOFF"):
                close = previous_closes.get(ex)
                if close is None or close <= 0:
                    raise ValueError("ADJUSTMENT_REFERENCE_MISSING")
                if kind == "CASH_DIVIDEND":
                    distribution = float(action["amount"])
                else:
                    if not spin_prices or ex not in spin_prices:
                        raise ValueError("SPINOFF_REFERENCE_MISSING")
                    distribution = float(action["ratio_to"]) * spin_prices[ex]
                factor = 1 - distribution / close
                if factor <= 0:
                    raise ValueError("INVALID_ADJUSTMENT_FACTOR")
                price_factor *= factor
        output.append(
            row.model_copy(
                update={
                    **{k: getattr(row, k) * price_factor for k in ("open", "high", "low", "close")},
                    "vwap": row.vwap * price_factor if row.vwap is not None else None,
                    "volume": round(row.volume * volume_factor),
                }
            )
        )
    return output


def validate_bar(bar: Bar) -> str | None:
    import math

    if not all(
        math.isfinite(getattr(bar, k)) and getattr(bar, k) > 0
        for k in ("open", "high", "low", "close")
    ):
        return "INVALID_PRICE"
    if not bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high:
        return "OHLC_ORDER"
    if bar.volume < 0:
        return "NEGATIVE_VOLUME"
    return None
