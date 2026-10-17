import asyncio
import json

class EventBus:
    def __init__(self):
        self._queues = {}

    def subscribe(self, tenant_id):
        if not tenant_id:
            raise ValueError('A verified tenant is required')
        q = asyncio.Queue(maxsize=100)
        self._queues[q] = tenant_id
        return q

    def unsubscribe(self, q):
        self._queues.pop(q, None)

    async def broadcast(self, event_type, payload, tenant_id=None):
        self.broadcast_sync(event_type, payload, tenant_id)

    def broadcast_sync(self, event_type, payload, tenant_id=None):
        if not tenant_id:
            return
        message = f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"
        for q, tenant in list(self._queues.items()):
            if tenant == tenant_id and not q.full():
                q.put_nowait(message)

event_bus = EventBus()
