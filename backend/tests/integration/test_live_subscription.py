import asyncio

from atsdata.stores.postgres.live import LiveState


def test_python_subscription_iterator_uses_pinned_postgres_bridge(service):
    async def check():
        subscription = service.subscribe(["AAPL"], ["trades"], consumer="iterator-test")
        iterator = subscription.__aiter__()
        pending = asyncio.create_task(anext(iterator))
        await asyncio.wait_for(subscription.ready.wait(), 5)
        i, _ = service.instrument("AAPL")
        event = {
            "instrument_id": i["instrument_id"],
            "kind": "trades",
            "provider": "alpaca",
            "feed": "IEX",
            "price": 171.1,
            "size": 1,
        }
        LiveState().publish("trades", event)
        received = await asyncio.wait_for(pending, 5)
        assert received == event
        await iterator.aclose()

    asyncio.run(check())
