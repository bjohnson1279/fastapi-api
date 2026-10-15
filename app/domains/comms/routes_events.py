from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
import asyncio
from app.domains.comms.event_bus import event_bus

router = APIRouter()

@router.get("/")
async def get_events(request: Request):
    q = event_bus.subscribe(request.state.tenant_id)
    
    async def event_generator():
        try:
            deadline = asyncio.get_running_loop().time() + 60
            while True:
                if asyncio.get_running_loop().time() >= deadline:
                    from app.core.auth import authenticate
                    try:
                        await authenticate(request.headers.get('authorization'))
                    except Exception:
                        break
                    deadline = asyncio.get_running_loop().time() + 60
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
