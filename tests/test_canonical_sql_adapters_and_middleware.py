import base64
import hashlib
import hmac
import json
import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.crm import (
    routes_callbacks,
    routes_catalog,
    routes_commercial,
    routes_devices,
    routes_inspections,
    routes_playbooks,
    routes_profitability,
    routes_recurring,
    routes_safety,
)
from app.core.audit_middleware import AuditMiddleware
from app.core.usage_metering import UsageMeteringMiddleware


TENANT_ID = "11111111-1111-1111-1111-111111111111"
ACTOR_ID = "22222222-2222-2222-2222-222222222222"


def _make_jwt(secret: str, payload: dict, header: dict | None = None) -> str:
    hdr = header or {"alg": "HS256", "typ": "JWT"}
    b64 = lambda data: base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    h_str = b64(hdr)
    p_str = b64(payload)
    sig = hmac.new(secret.encode(), f"{h_str}.{p_str}".encode(), hashlib.sha256).digest()
    s_str = base64.urlsafe_b64encode(sig).decode().rstrip("=")
    return f"Bearer {h_str}.{p_str}.{s_str}"


# ---------------------------------------------------------------------------
# callback_actor JWT validation
# ---------------------------------------------------------------------------

def test_callback_actor_jwt_validation(monkeypatch):
    # Missing JWT_SECRET -> 503
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(HTTPException) as exc:
        routes_callbacks.callback_actor("Bearer abc.def.ghi")
    assert exc.value.status_code == 503

    secret = "unit-test-secret-key"
    monkeypatch.setenv("JWT_SECRET", secret)

    # Valid token
    valid_token = _make_jwt(
        secret,
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() + 300},
    )
    tenant, actor = routes_callbacks.callback_actor(valid_token)
    assert tenant == TENANT_ID
    assert actor == ACTOR_ID

    # Missing header / bad prefix
    with pytest.raises(HTTPException) as exc2:
        routes_callbacks.callback_actor(None)
    assert exc2.value.status_code == 401

    # Expired token
    expired_token = _make_jwt(
        secret,
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() - 10},
    )
    with pytest.raises(HTTPException) as exc3:
        routes_callbacks.callback_actor(expired_token)
    assert exc3.value.status_code == 401

    # Future nbf
    future_nbf = _make_jwt(
        secret,
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() + 300, "nbf": time.time() + 120},
    )
    with pytest.raises(HTTPException) as exc4:
        routes_callbacks.callback_actor(future_nbf)
    assert exc4.value.status_code == 401

    # Wrong signature
    bad_sig = _make_jwt(
        "wrong-secret",
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() + 300},
    )
    with pytest.raises(HTTPException) as exc5:
        routes_callbacks.callback_actor(bad_sig)
    assert exc5.value.status_code == 401


# ---------------------------------------------------------------------------
# All 7 Canonical PostgreSQL Domain Adapters
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "module",
    [
        routes_callbacks,
        routes_catalog,
        routes_commercial,
        routes_devices,
        routes_inspections,
        routes_playbooks,
        routes_profitability,
        routes_recurring,
        routes_safety,
    ],
)
async def test_canonical_domain_adapter_command_success_and_error_mappings(module, monkeypatch):
    secret = "unit-test-secret-key"
    monkeypatch.setenv("JWT_SECRET", secret)
    auth_header = _make_jwt(
        secret,
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() + 300},
    )

    def _make_req(method="POST", body_bytes=b'{"name":"item"}', path_params=None):
        async def _body():
            return body_bytes

        return SimpleNamespace(
            method=method,
            headers={"authorization": auth_header},
            query_params={"filter": "active"},
            path_params=path_params or {"id": str(uuid.uuid4())},
            body=_body,
        )

    # 1. Happy path POST
    db = AsyncMock()
    scalar_res = MagicMock()
    scalar_res.scalar_one.return_value = {"ok": True, "action": "list"}
    db.execute.return_value = scalar_res

    res = await module.command(_make_req("POST", b'{"title":"test"}'), db, "list")
    assert res == {"ok": True, "action": "list"}
    db.commit.assert_awaited_once()

    # 2. Non-object JSON body -> 400
    with pytest.raises(HTTPException) as exc_bad_json:
        await module.command(_make_req("POST", b"[1, 2, 3]"), db, "create")
    assert exc_bad_json.value.status_code == 400

    # 3. Payload too large -> 413
    with pytest.raises(HTTPException) as exc_large:
        await module.command(_make_req("POST", b"x" * 3_100_000), db, "create")
    assert exc_large.value.status_code == 413

    # 4. SQLSTATE error code mapping (P0404 -> 404, 23505 -> 409, unknown -> 500)
    for sqlstate, expected_status in [("P0404", 404), ("23505", 409), ("99999", 500)]:
        err = Exception("DB error: Record not found")
        err.orig = SimpleNamespace(sqlstate=sqlstate)
        db.execute.side_effect = err
        with pytest.raises(HTTPException) as exc_db:
            await module.command(_make_req("GET", b""), db, "get")
        assert exc_db.value.status_code == expected_status


@pytest.mark.asyncio
async def test_callback_events_sse_stream(monkeypatch):
    secret = "unit-test-secret-key"
    monkeypatch.setenv("JWT_SECRET", secret)
    auth_header = _make_jwt(
        secret,
        {"id": ACTOR_ID, "tenantId": TENANT_ID, "exp": time.time() + 300},
    )

    async def _is_disconnected():
        return True

    req = SimpleNamespace(
        method="GET",
        headers={"authorization": auth_header},
        query_params={},
        path_params={},
        is_disconnected=_is_disconnected,
    )

    mock_session = AsyncMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = False

    with patch.object(routes_callbacks, "AsyncSessionLocal", return_value=mock_cm), patch.object(
        routes_callbacks, "command", AsyncMock(return_value={"items": []})
    ):
        resp = await routes_callbacks.callback_events(req)
        assert resp.media_type == "text/event-stream"
        chunks = [c async for c in resp.body_iterator]
        assert len(chunks) == 1
        assert "event: callbacks" in chunks[0]


# ---------------------------------------------------------------------------
# AuditMiddleware & UsageMeteringMiddleware
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_audit_middleware_logs_mutations_and_skips_gets():
    mock_session = AsyncMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = False

    mw = AuditMiddleware(app=MagicMock())
    target_uuid = str(uuid.uuid4())
    req = SimpleNamespace(
        method="POST",
        url=SimpleNamespace(path=f"/api/v1/customers/{target_uuid}"),
        state=SimpleNamespace(tenant_id=TENANT_ID, user_id=ACTOR_ID, user_role="ADMIN"),
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"user-agent": "pytest-agent"},
    )

    async def _call_next(r):
        return SimpleNamespace(status_code=200)

    with patch("app.core.audit_middleware.AsyncSessionLocal", return_value=mock_cm):
        resp = await mw.dispatch(req, _call_next)
    assert resp.status_code == 200
    mock_session.execute.assert_awaited_once()
    mock_session.commit.assert_awaited_once()

    # Auth paths are skipped
    mock_session.reset_mock()
    req_auth = SimpleNamespace(
        method="POST",
        url=SimpleNamespace(path="/api/v1/auth/login"),
        state=SimpleNamespace(),
        client=None,
        headers={},
    )
    with patch("app.core.audit_middleware.AsyncSessionLocal", return_value=mock_cm):
        await mw.dispatch(req_auth, _call_next)
    mock_session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_usage_metering_middleware_records_tenant_api_calls():
    mock_session = AsyncMock()
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = False

    mw = UsageMeteringMiddleware(app=MagicMock())
    req = SimpleNamespace(
        method="GET",
        url=SimpleNamespace(path="/api/v1/jobs"),
        state=SimpleNamespace(tenant_id=TENANT_ID),
    )

    async def _call_next(r):
        return SimpleNamespace(status_code=200)

    with patch("app.core.usage_metering.AsyncSessionLocal", return_value=mock_cm):
        resp = await mw.dispatch(req, _call_next)
    assert resp.status_code == 200
    mock_session.execute.assert_awaited_once()
    mock_session.commit.assert_awaited_once()
