import asyncio
import json
from datetime import datetime

import websockets

from atsdata.domain.models import ProviderUnavailable, Unauthorized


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


class AlpacaStream:
    id = "alpaca"
    feed = "IEX"

    def __init__(self, key, secret):
        self.key = key
        self.secret = secret
        self.ws = None

    async def connect(self):
        self.ws = await websockets.connect(
            "wss://stream.data.alpaca.markets/v2/iex",
            open_timeout=15,
            ping_interval=20,
            ping_timeout=20,
        )
        await asyncio.wait_for(self.ws.recv(), 10)
        await self.ws.send(json.dumps({"action": "auth", "key": self.key, "secret": self.secret}))
        result = json.loads(await asyncio.wait_for(self.ws.recv(), 10))
        if not any(r.get("msg") == "authenticated" for r in result):
            await self.ws.close()
            raise Unauthorized()

    async def subscriptions(self, action, channels):
        if not self.ws:
            raise ProviderUnavailable()
        await self.ws.send(json.dumps({"action": action, **channels}))

    async def receive(self):
        if not self.ws:
            raise ProviderUnavailable()
        return json.loads(await self.ws.recv())

    async def close(self):
        if self.ws:
            await self.ws.close()
