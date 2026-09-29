import asyncio
import json
from typing import Set

class EventBus:
    def __init__(self):
        self._queues: Set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q = asyncio.Queue()
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        if q in self._queues:
            self._queues.remove(q)

    async def broadcast(self, event_type: str, payload: dict):
        message = f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"
        for q in list(self._queues):
            await q.put(message)

event_bus = EventBus()
