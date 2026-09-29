from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
import asyncio
from app.domains.comms.event_bus import event_bus

router = APIRouter()

@router.get("/")
async def get_events(request: Request):
    q = event_bus.subscribe()
    
    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                
                try:
                    message = await asyncio.wait_for(q.get(), timeout=1.0)
                    yield message
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            pass
        finally:
            event_bus.unsubscribe(q)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
