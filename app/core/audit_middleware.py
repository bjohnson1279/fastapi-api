from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import text
from app.core.database import AsyncSessionLocal
import json
import re

SENSITIVE_KEYS = {"password", "password_hash", "passwordHash", "token", "secret", "api_key"}


def _sanitize_payload(obj):
    if isinstance(obj, dict):
        return {k: ("***" if k in SENSITIVE_KEYS else _sanitize_payload(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_payload(item) for item in obj]
    return obj


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        new_values = {}
        is_mutation = request.method in ["POST", "PUT", "PATCH", "DELETE"]
        skip_audit = "/auth" in request.url.path or "/health" in request.url.path
        if is_mutation and not skip_audit:
            try:
                raw_body = await request.body()
                if raw_body:
                    parsed = json.loads(raw_body.decode("utf-8"))
                    new_values = _sanitize_payload(parsed) if isinstance(parsed, (dict, list)) else {}
            except Exception:
                new_values = {}

        response = await call_next(request)
        
        # Only capture mutations
        if is_mutation and not skip_audit:
            tenant_id = getattr(request.state, "tenant_id", "00000000-0000-0000-0000-000000000000")
            actor_id = getattr(request.state, "user_id", None)
            actor_role = getattr(request.state, "user_role", None)
            action = request.method
            ip_address = request.client.host if request.client else None
            user_agent = request.headers.get("user-agent", None)
            
            # Extract entityType and entityId
            parts = request.url.path.strip("/").split("/")
            entity_type = "unknown"
            entity_id = "00000000-0000-0000-0000-000000000000"
            
            uuid_regex = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.IGNORECASE)
            for part in parts:
                if part in ["api", "v1"]: continue
                if uuid_regex.match(part):
                    entity_id = part
                elif entity_type == "unknown":
                    entity_type = part

            async with AsyncSessionLocal() as session:
                try:
                    await session.execute(
                        text("""
                            INSERT INTO audit_logs (id, tenant_id, actor_id, actor_role, action, entity_type, entity_id, new_values, ip_address, user_agent, created_at)
                            VALUES (gen_random_uuid(), :tenant_id, :actor_id, :actor_role, :action, :entity_type, :entity_id, :new_values, :ip_address, :user_agent, NOW())
                        """),
                        {
                            "tenant_id": tenant_id,
                            "actor_id": actor_id,
                            "actor_role": actor_role,
                            "action": action,
                            "entity_type": entity_type,
                            "entity_id": entity_id,
                            "new_values": json.dumps(new_values),
                            "ip_address": ip_address,
                            "user_agent": user_agent
                        }
                    )
                    await session.commit()
                except Exception as e:
                    print(f"Failed to record Audit Log: {e}")
                    
        return response
