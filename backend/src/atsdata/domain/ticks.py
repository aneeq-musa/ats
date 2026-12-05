from datetime import datetime


def canonical_tick(raw, kind, instrument_id, feed="IEX"):
    ts = datetime.fromisoformat(raw["t"].replace("Z", "+00:00"))
    common = dict(
        instrument_id=instrument_id,
        ts=ts.isoformat(),
        raw_timestamp=raw["t"],
        event_time=ts.isoformat(),
        available_at=ts.isoformat(),
        provider="alpaca",
        feed=feed,
        conditions=raw.get("c", []),
        tape=raw.get("z"),
        kind=kind,
    )
    if kind == "trades":
        return dict(
            common, price=raw["p"], size=raw["s"], exchange=raw.get("x"), trade_id=str(raw["i"])
        )
    return dict(
        common,
        bid=raw["bp"],
        bid_size=raw["bs"],
        ask=raw["ap"],
        ask_size=raw["as"],
        bid_exch=raw.get("bx"),
        ask_exch=raw.get("ax"),
    )
