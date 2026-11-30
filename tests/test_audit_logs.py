"""Unit tests for FastAPI GET /api/v1/audit-logs."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core.routes_audit_logs import get_audit_logs


def _make_request(tenant_id=None):
    req = Request({"type": "http", "method": "GET", "path": "/api/v1/audit-logs", "headers": [], "query_string": b""})
    if tenant_id:
        req.state.tenant_id = tenant_id
    return req


@pytest.mark.asyncio
async def test_audit_logs_auth_validation_and_query():
    db = AsyncMock()

    with pytest.raises(HTTPException) as exc401:
        await get_audit_logs(_make_request(None), None, None, 50, db)
    assert exc401.value.status_code == 401

    tenant_id = "11111111-1111-1111-1111-111111111111"
    with pytest.raises(HTTPException) as exc400:
        await get_audit_logs(_make_request(tenant_id), "Customer", "not-a-uuid", 50, db)
    assert exc400.value.status_code == 400

    fake_result = MagicMock()
    fake_result.mappings.return_value.all.return_value = [
        {
            "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "tenant_id": tenant_id,
            "actor_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "actor_role": "MANAGER",
            "action": "PATCH",
            "entity_type": "Customer",
            "entity_id": "22222222-2222-2222-2222-222222222222",
            "new_values": {"status": "ACTIVE"},
            "ip_address": "127.0.0.1",
            "user_agent": "pytest",
            "created_at": datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc),
        }
    ]
    db.execute.return_value = fake_result

    rows = await get_audit_logs(
        _make_request(tenant_id),
        entityType="Customer",
        entityId="22222222-2222-2222-2222-222222222222",
        limit=500,
        db=db,
    )
    assert len(rows) == 1
    assert rows[0]["actorRole"] == "MANAGER"
    assert rows[0]["entityType"] == "Customer"
    assert rows[0]["newValues"] == {"status": "ACTIVE"}
    # Verify limit was clamped to 200
    assert db.execute.call_args[0][1]["limit"] == 200
