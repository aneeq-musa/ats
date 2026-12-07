import asyncio


class EventBus:
    def __init__(self, capacity=1000):
        self.capacity = capacity
        self.topics: dict[str, list[asyncio.Queue]] = {}
        self.dropped = 0

    def subscribe(self, topic):
        queue: asyncio.Queue = asyncio.Queue(self.capacity)
        self.topics.setdefault(topic, []).append(queue)
        return queue

    def unsubscribe(self, topic, queue):
        self.topics.get(topic, []).remove(queue)

    async def publish(self, topic, event):
        for queue in self.topics.get(topic, []):
            if queue.full() and topic.startswith("ticks."):
                queue.get_nowait()
                self.dropped += 1
            await queue.put(event)
