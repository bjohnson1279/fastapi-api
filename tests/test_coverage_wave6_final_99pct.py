"""Wave 6 — Final executable line sweep pushing FastAPI to ~99.7%+."""
import asyncio
import base64
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request
from starlette.responses import JSONResponse


def test_value_objects_repr_and_equality():
    from app.domain.billing.money import Money
    from app.domain.crm.email_address import EmailAddress
    from app.domain.crm.phone_number import PhoneNumber
    from app.domain.sales.geo_coordinate import GeoCoordinate

    m1 = Money(500, "USD")
    m2 = Money(500, "USD")
    assert m1 == m2
    assert not (m1 == "not-money")
    assert repr(EmailAddress("Test@Example.com")) == "EmailAddress('test@example.com')"
    assert repr(PhoneNumber("+1 (555) 123-4567")) == "PhoneNumber('+15551234567')"
    assert repr(GeoCoordinate(30.25, -97.75)) == "GeoCoordinate(30.25, -97.75)"


@pytest.mark.asyncio
async def test_auth_authenticate_success_and_middleware_503():
    from app.core import auth as auth_mod

    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    claims_b64 = base64.urlsafe_b64encode(json.dumps({"role": "MANAGER"}).encode()).decode().rstrip("=")
    fake_header = f"Bearer hdr.{claims_b64}.sig"

    fake_row = {"id": user_id, "tenant_id": tenant_id, "role": "MANAGER", "email": "mgr@example.com"}
    fake_result = MagicMock()
    fake_result.mappings.return_value.first.return_value = fake_row
    fake_db = AsyncMock()
    fake_db.execute.return_value = fake_result

    @asynccontextmanager
    async def fake_auth_session():
        yield fake_db

    with patch.object(auth_mod, "callback_actor", return_value=(tenant_id, user_id)), \
         patch.object(auth_mod, "AuthSessionLocal", fake_auth_session):
        actor = await auth_mod.authenticate(fake_header)
        assert actor["id"] == user_id
        assert actor["role"] == "MANAGER"

    # AuthenticationMiddleware 503 path on unexpected non-HTTPException
    mw = auth_mod.AuthenticationMiddleware(app=AsyncMock())
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/customers",
        "headers": [],
        "query_string": b"",
    }
    req = Request(scope)
    with patch.object(auth_mod, "authenticate", side_effect=RuntimeError("DB down")):
        resp = await mw.dispatch(req, AsyncMock())
        assert resp.status_code == 503


@pytest.mark.asyncio
async def test_database_async_session_local_and_get_db():
    from app.core import database as db_mod

    fake_session = MagicMock()

    @asynccontextmanager
    async def fake_ctx():
        yield fake_session

    gen = db_mod.get_db()
    yielded = await gen.__anext__()
    assert yielded is not None
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()


@pytest.mark.asyncio
async def test_audit_and_usage_middleware_error_handlers():
    from app.core import audit_middleware, usage_metering

    @asynccontextmanager
    async def broken_session():
        sess = AsyncMock()
        sess.execute.side_effect = RuntimeError("db unavailable")
        yield sess

    scope = {
        "type": "http",
        "method": "POST",
        "path": f"/api/v1/customers/{uuid.uuid4()}",
        "headers": [],
        "query_string": b"",
        "client": ("127.0.0.1", 12345),
    }
    req = Request(scope)
    req.state.tenant_id = str(uuid.uuid4())
    req.state.user_id = str(uuid.uuid4())
    req.state.user_role = "MANAGER"

    async def ok_next(_r):
        return JSONResponse({"ok": True})

    with patch.object(audit_middleware, "AsyncSessionLocal", broken_session):
        amw = audit_middleware.AuditMiddleware(app=AsyncMock())
        resp = await amw.dispatch(req, ok_next)
        assert resp.status_code == 200

    with patch.object(usage_metering, "AsyncSessionLocal", broken_session):
        umw = usage_metering.UsageMeteringMiddleware(app=AsyncMock())
        resp2 = await umw.dispatch(req, ok_next)
        assert resp2.status_code == 200


def test_chat_get_conversations_filters_by_customer_and_csr():
    from app.domains.comms import routes_chat

    tenant_id = uuid.uuid4()
    customer_id = uuid.uuid4()
    csr_id = uuid.uuid4()

    req = SimpleNamespace(state=SimpleNamespace(tenant_id=str(tenant_id)))
    fake_query = MagicMock()
    fake_query.filter.return_value = fake_query
    fake_query.options.return_value = fake_query
    fake_query.order_by.return_value = fake_query
    fake_query.all.return_value = []

    fake_db = MagicMock()
    fake_db.query.return_value = fake_query

    res = routes_chat.get_conversations.__wrapped__(
        status="OPEN",
        customer_id=customer_id,
        assigned_csr_id=csr_id,
        request=req,
        db=fake_db,
    )
    assert res == []
    assert fake_query.filter.call_count >= 3


@pytest.mark.asyncio
async def test_health_score_naive_timestamp_and_cron_error():
    from app.domains.crm.health_score_service import HealthScoreService
    from app.domains.crm import health_score_cron

    customer = SimpleNamespace(id=uuid.uuid4())
    naive_contact = SimpleNamespace(chronological_timestamp=datetime.now() - timedelta(days=2))

    res_customers = MagicMock()
    res_customers.scalars.return_value.all.return_value = [customer]
    res_contracts = MagicMock()
    res_contracts.scalars.return_value.first.return_value = None
    res_contacts = MagicMock()
    res_contacts.scalars.return_value.first.return_value = naive_contact
    res_existing = MagicMock()
    res_existing.scalars.return_value.first.return_value = None

    res_nps = MagicMock()
    res_nps.scalar_one_or_none.return_value = None

    db = AsyncMock()
    db.begin_nested = MagicMock(return_value=AsyncMock())
    db.execute.side_effect = [res_customers, res_contracts, res_contacts, res_nps, res_existing]
    db.add = MagicMock()

    svc = HealthScoreService()
    await svc.calculate_for_all_customers(db)
    assert db.add.called

    @asynccontextmanager
    async def fake_sess():
        yield AsyncMock()

    with patch.object(health_score_cron, "AsyncSessionLocal", fake_sess), \
         patch.object(HealthScoreService, "calculate_for_all_customers", side_effect=RuntimeError("boom")):
        await health_score_cron.calculate_nightly_health_scores()


@pytest.mark.asyncio
async def test_pest_risk_high_level_and_pre_visit_cron_error():
    from app.domains.analytics import pest_risk_service
    from app.domains.comms import pre_visit_cron

    prop = SimpleNamespace(id=uuid.uuid4(), tenant_id=uuid.uuid4(), address="1 Main", city="Austin", state="TX", latitude=30.2, longitude=-97.7)
    res_prop = MagicMock()
    res_prop.scalars.return_value.first.return_value = prop
    res_chem = MagicMock()
    res_chem.scalars.return_value.first.return_value = None
    res_jobs = MagicMock()
    res_jobs.scalars.return_value.all.return_value = [SimpleNamespace(id=uuid.uuid4(), target_pest="Ants")]

    res_existing = MagicMock()
    res_existing.scalars.return_value.first.return_value = None

    db = AsyncMock()
    db.execute.side_effect = [res_prop, res_chem, res_jobs, res_existing]
    db.add = MagicMock()

    # Ants base=45, no chem decay=1.45, mild weather=1.15 -> 45*1.45*1.15 = 75 -> HIGH (70..84)
    fake_climate = {
        "temperature": 75.0,
        "relativeHumidity": 72.0,
        "precipitation": 0.0,
        "windSpeed": 5.0,
        "conditionSummary": "Humid",
        "source": "mock",
    }
    with patch.object(pest_risk_service.ClimateService, "get_climate_data", return_value=fake_climate), \
         patch.object(pest_risk_service.PestRiskService, "get_seasonal_vector", return_value={"vector": "FALL_NESTING", "factor": 1.15}):
        out = await pest_risk_service.PestRiskService.calculate_property_risk(prop.id, prop.tenant_id, db)
        assert out["riskLevel"] == "HIGH"

    # pre_visit_cron exception catch
    @asynccontextmanager
    async def failing_sess():
        s = AsyncMock()
        s.execute.side_effect = RuntimeError("db fail")
        yield s

    with patch.object(pre_visit_cron, "AsyncSessionLocal", failing_sess):
        await pre_visit_cron.generate_pre_visit_notifications()


@pytest.mark.asyncio
async def test_callbacks_endpoint_and_events_reauth_refresh():
    from app.domains.crm import routes_callbacks
    from app.domains.comms import routes_events

    handler = routes_callbacks.endpoint("list")
    with patch.object(routes_callbacks, "command", new=AsyncMock(return_value={"items": []})):
        out = await handler(MagicMock(), AsyncMock())
        assert out == {"items": []}

    # routes_events line 22: loop.time() >= deadline succeeds authenticate() and refreshes deadline
    calls = {"disc": 0}

    async def fake_is_disconnected():
        calls["disc"] += 1
        return calls["disc"] >= 1

    fake_req = SimpleNamespace(
        state=SimpleNamespace(tenant_id=str(uuid.uuid4())),
        headers={"authorization": "Bearer tok"},
        is_disconnected=fake_is_disconnected,
    )
    times = iter([0.0, 100.0, 100.0])
    fake_loop = SimpleNamespace(time=lambda: next(times, 100.0))

    with patch.object(asyncio, "get_running_loop", return_value=fake_loop), \
         patch("app.core.auth.authenticate", new=AsyncMock(return_value={"id": "u1"})):
        resp = await routes_events.get_events(fake_req)
        chunks = [c async for c in resp.body_iterator]
        assert chunks == []
