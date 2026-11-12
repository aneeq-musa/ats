import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from atsdata.providers.alpaca_stream import canonical_tick
from atsdata.realtime.aggregator import MinuteAggregator
from atsdata.realtime.bus import EventBus
from atsdata.realtime.reconciler import patch_disconnect
from atsdata.stores.postgres.db import connect
from atsdata.stores.postgres.live import LiveState


def test_07_31st_subscription_rejected_and_refcounts_shared(service):
    with connect() as c:
        c.execute("TRUNCATE live_subscriptions")
    service.live = LiveState()
    refs = [{"instrument_id": str(i), "ticker": f"S{i}"} for i in range(31)]
    assert service.live.subscribe("a", refs[:30], ["trades"])["status"] == "SUBSCRIBED"
    assert service.live.subscribe("b", refs[:30], ["trades"])["slots_used"] == 30
    assert service.live.subscribe("a", refs[30:], ["trades"])["status"] == "LIVE_LIMIT_REACHED"
    assert service.live.subscribe("a", refs[:1], ["quotes"])["status"] == "LIVE_LIMIT_REACHED"
    service.live.release("a")
    assert service.live.subscribe("c", refs[30:], ["trades"])["status"] == "LIVE_LIMIT_REACHED"
    service.live.release("b")
    assert service.live.subscribe("c", refs[30:], ["trades"])["status"] == "SUBSCRIBED"


def test_gap_patch_is_durable_and_same_feed(service):
    i, _ = service.instrument("AAPL")
    start = datetime(2024, 4, 1, 13, 30, tzinfo=UTC)
    ids = patch_disconnect(service, [i], start, start + timedelta(minutes=2))
    job = service.queue.claim("patch", [1])
    assert ids == [job["id"]] and job["payload"]["feed"] == "IEX"
    assert job["payload"]["start"] == start.isoformat()


def test_recorded_ticks_aggregate_and_quote_normalization(service):
    q = next(
        r
        for r in json.loads(Path("tests/fixtures/alpaca_stream.json").read_text())
        if r["T"] == "q"
    )
    quote = canonical_tick(q, "quotes", "sid")
    assert quote["feed"] == "IEX" and quote["bid"] <= quote["ask"]
    assert quote["raw_timestamp"] == q["t"]
    ticks = json.loads(Path("tests/fixtures/alpaca_stream_trades.json").read_text())["messages"]
    a = MinuteAggregator(service.calendar)
    keys = []
    for raw in ticks:
        if raw["T"] == "t":
            key = a.trade(canonical_tick(raw, "trades", "sid"))
            if key:
                keys.append(key)
    assert keys
    key = keys[0]
    bar = a.bar(key)
    assert bar.source_kind == "LIVE_AGG" and bar.feed == "IEX"
    assert a.in_progress(key, datetime.now(UTC))
    assert a.in_progress(key, datetime.now(UTC)) is None
    assert a.ready(datetime.now(UTC) + timedelta(days=1))


def test_bounded_bus_drops_ticks_never_bars():
    async def check():
        bus = EventBus(1)
        q = bus.subscribe("ticks.sid")
        await bus.publish("ticks.sid", 1)
        await bus.publish("ticks.sid", 2)
        assert await q.get() == 2 and bus.dropped == 1
        bars = bus.subscribe("bars.sid")
        await bus.publish("bars.sid", 1)
        pending = asyncio.create_task(bus.publish("bars.sid", 2))
        await asyncio.sleep(0)
        assert not pending.done()
        assert await bars.get() == 1
        await pending
        assert await bars.get() == 2

    asyncio.run(check())
