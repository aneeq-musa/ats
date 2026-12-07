"""Single-replica upstream owner. Postgres bridges requests from app to gateway."""

import asyncio
import os
from datetime import UTC, datetime, timedelta

from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.domain.ticks import canonical_tick
from atsdata.providers.alpaca_stream import AlpacaStream
from atsdata.realtime.aggregator import MinuteAggregator
from atsdata.realtime.bus import EventBus
from atsdata.realtime.reconciler import patch_disconnect
from atsdata.runtime import create_service
from atsdata.stores.postgres.db import connect
from atsdata.stores.postgres.live import LiveState


async def run():
    service = create_service(0)
    live = LiveState()
    stream = AlpacaStream(os.environ["ALPACA_KEY_ID"], os.environ["ALPACA_SECRET_KEY"])
    aggregate = MinuteAggregator(service.calendar)
    instrument_calendars = {}
    bus = EventBus()
    disconnected = None
    delay = 1
    # Extra defense against accidental scale-up: only one process owns the account connection.
    with connect() as owner:
        if not owner.execute("SELECT pg_try_advisory_lock(198503) AS owns").fetchone()["owns"]:
            raise RuntimeError("gateway singleton already running")
        while True:
            desired = []
            try:
                service.transport.control.license("alpaca")
                await stream.connect()
                live.gateway_update(True, reconnect=disconnected is not None)
                if disconnected:
                    now = datetime.now(UTC)
                    refs = [{"instrument_id": r["instrument_id"]} for r in live.desired()]
                    patch_disconnect(service, refs, disconnected, now)
                    disconnected = None
                active: dict[str, set[str]] = {"trades": set(), "quotes": set()}
                delay = 1
                while True:
                    desired = live.desired()
                    live.gateway_update(True, dropped=bus.dropped)
                    symbol_refs = {r["symbol"]: r["instrument_id"] for r in desired}
                    target = {
                        ch: {r["symbol"] for r in desired if r["channel"] == ch} for ch in active
                    }
                    for action, diff in [
                        ("subscribe", {k: list(target[k] - active[k]) for k in active}),
                        ("unsubscribe", {k: list(active[k] - target[k]) for k in active}),
                    ]:
                        if any(diff.values()):
                            await stream.subscriptions(action, diff)
                    active = target
                    try:
                        messages = await asyncio.wait_for(stream.receive(), 1)
                    except asyncio.TimeoutError:
                        messages = []
                    now = datetime.now(UTC)
                    for raw in messages:
                        if raw.get("T") == "error":
                            raise RuntimeError("UPSTREAM_STREAM_ERROR")
                        if raw.get("T") not in ("t", "q"):
                            if raw.get("T") not in ("success", "subscription"):
                                service.records.quarantine(
                                    "stream",
                                    symbol_refs.get(raw.get("S"), "UNRESOLVED"),
                                    "alpaca",
                                    raw,
                                    "UNVERIFIED_STREAM_MESSAGE",
                                )
                            continue
                        if raw.get("S") not in symbol_refs:
                            continue
                        kind = "trades" if raw["T"] == "t" else "quotes"
                        sid = symbol_refs[raw["S"]]
                        tick = canonical_tick(raw, kind, sid)
                        await bus.publish("ticks." + sid, tick)
                        live.publish(kind, tick)
                        if kind == "quotes":
                            live.save_quote(sid, tick)
                        else:
                            if sid not in instrument_calendars:
                                instrument, _ = service.instrument(sid)
                                if not instrument:
                                    continue
                                instrument_calendars[sid] = service.instrument_calendar(instrument)
                            key = aggregate.trade(tick, instrument_calendars[sid])
                            if key:
                                bar = aggregate.in_progress(key, now)
                                if bar:
                                    await bus.publish(
                                        "bars.1m." + sid,
                                        dict(bar.model_dump(mode="json"), is_final=False),
                                    )
                    if messages:
                        live.gateway_update(
                            True, messages=len(messages), last_event=now, dropped=bus.dropped
                        )
                    for bar in aggregate.ready(now):
                        await bus.publish(
                            "bars.1m." + bar.instrument_id,
                            dict(bar.model_dump(mode="json"), is_final=True),
                        )
                        service.store.write(
                            CoverageKey(
                                instrument_id=bar.instrument_id,
                                dataset="bars",
                                timeframe="1m",
                                feed="IEX",
                            ),
                            TimeRange(start=bar.ts, end=bar.ts + timedelta(minutes=1)),
                            [bar],
                            "alpaca",
                            volatile_until=now + timedelta(minutes=20),
                        )
                        live.publish("bars_1m", dict(bar.model_dump(mode="json"), is_final=True))
            except Exception as exc:
                live.gateway_update(
                    False, reconnect=True, dropped=bus.dropped, error_code=type(exc).__name__
                )
                disconnected = disconnected or (datetime.now(UTC) - timedelta(minutes=1)).replace(
                    second=0, microsecond=0
                )
                await stream.close()
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)


def main():
    asyncio.run(run())


if __name__ == "__main__":
    main()
