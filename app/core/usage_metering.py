from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import text
from app.core.database import AsyncSessionLocal
import datetime

class UsageMeteringMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        
        # Fire-and-forget or async task is better, but this will work for now
        # We can extract the tenant_id from the user if they are logged in.
        # For now, we will extract it from the request state if auth middleware sets it.
        tenant_id = getattr(request.state, "tenant_id", None)
        
        if tenant_id and request.url.path.startswith("/api"):
            endpoint = request.url.path
            method = request.method
            today = datetime.date.today()
            
            async with AsyncSessionLocal() as session:
                try:
                    await session.execute(
                        text("""
                            INSERT INTO api_usage_metrics (id, tenant_id, endpoint, method, date, request_count)
                            VALUES (gen_random_uuid(), :tenant_id, :endpoint, :method, :date, 1)
                            ON CONFLICT (tenant_id, endpoint, method, date) 
                            DO UPDATE SET request_count = api_usage_metrics.request_count + 1
                        """),
                        {
                            "tenant_id": tenant_id,
                            "endpoint": endpoint,
                            "method": method,
                            "date": today
                        }
                    )
                    await session.commit()
                except Exception as e:
                    print(f"Failed to record API usage: {e}")
                    
        return response
