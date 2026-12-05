import asyncio
import inspect


class Subscription(dict):
    """JSON-compatible lease with Python async-iterator and callback forms."""

    def __init__(self, envelope, factory):
        super().__init__(envelope)
        self.factory = factory
        self.ready = asyncio.Event()

    def __aiter__(self):
        if self["data"]["status"] != "SUBSCRIBED":
            raise RuntimeError(self["data"]["status"])
        return self.factory(self.ready)

    def on_event(self, callback):
        async def consume():
            async for event in self:
                result = callback(event)
                if inspect.isawaitable(result):
                    await result

        return asyncio.create_task(consume())
