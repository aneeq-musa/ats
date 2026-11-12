import asyncio
import os

import pytest

from atsdata.providers.alpaca_stream import AlpacaStream
from atsdata.runtime import load_environment


@pytest.mark.live
def test_live_stream_auth_subscribe_reconnect():
    if os.environ.get("ATS_LIVE_TESTS") != "1":
        pytest.skip("explicit live opt-in required")
    load_environment()

    async def check():
        stream = AlpacaStream(os.environ["ALPACA_KEY_ID"], os.environ["ALPACA_SECRET_KEY"])
        try:
            await stream.connect()
            await stream.subscriptions("subscribe", {"quotes": ["AAPL"]})
            received = await asyncio.wait_for(stream.receive(), 10)
            assert any(r.get("T") == "subscription" for r in received)
            await stream.close()
            await stream.connect()
        finally:
            await stream.close()

    asyncio.run(check())
