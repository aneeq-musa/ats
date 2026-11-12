import asyncio
import json

import websockets

from atsdata.domain.models import ProviderUnavailable, Unauthorized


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
