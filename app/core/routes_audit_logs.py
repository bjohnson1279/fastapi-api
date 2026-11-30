import re
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db

router = APIRouter()
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)


@router.get("")
@router.get("/")
async def get_audit_logs(
    request: Request,
    entityType: Optional[str] = Query(default=None),
    entityId: Optional[str] = Query(default=None),
    limit: int = Query(default=50),
    db: AsyncSession = Depends(get_db),
):
    tenant_id = getattr(request.state, "tenant_id", None)
    if not tenant_id:
        raise HTTPException(status_code=401, detail="Unauthorized")

    clamped_limit = max(1, min(int(limit), 200))
    conditions = ["tenant_id = :tenant_id"]
    params = {"tenant_id": str(tenant_id), "limit": clamped_limit}

    if entityType:
        conditions.append("LOWER(entity_type) = LOWER(:entity_type)")
        params["entity_type"] = entityType

    if entityId:
        if not UUID_RE.match(entityId):
            raise HTTPException(status_code=400, detail="Invalid entityId format")
        conditions.append("entity_id = :entity_id")
        params["entity_id"] = entityId

    sql = text(
        f"""
        SELECT id, tenant_id, actor_id, actor_role, action, entity_type, entity_id,
               new_values, ip_address, user_agent, created_at
        FROM audit_logs
        WHERE {' AND '.join(conditions)}
        ORDER BY created_at DESC
        LIMIT :limit
        """
    )
    result = await db.execute(sql, params)
    rows = result.mappings().all()
    return [
        {
            "id": str(r["id"]),
            "tenantId": str(r["tenant_id"]),
            "actorId": str(r["actor_id"]) if r.get("actor_id") else None,
            "actorRole": r.get("actor_role"),
            "action": r["action"],
            "entityType": r["entity_type"],
            "entityId": str(r["entity_id"]),
            "newValues": r.get("new_values") or {},
            "ipAddress": r.get("ip_address"),
            "userAgent": r.get("user_agent"),
            "createdAt": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
        }
        for r in rows
    ]
