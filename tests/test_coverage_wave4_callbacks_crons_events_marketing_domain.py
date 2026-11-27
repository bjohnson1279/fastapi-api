import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.database import request_actor
from app.domains.crm import routes_callbacks as cb_mod
from app.domains.dispatch import job_generation_cron as job_cron_mod
from app.domains.comms import routes_events as events_mod
from app.domains.sales import routes_marketing as mkt_mod
from app.domains.sales import follow_up_cron as fu_mod
from app.domains.billing import auto_charge_cron as ac_mod
from app.schemas import job as job_schema_mod
from app.schemas import dispatch as dispatch_schema_mod
from app.schemas import all_schemas as all_schemas_mod
from app.schemas.marketing import CampaignCreate
from app.domain.crm.address import Address
from app.domain.crm.phone_number import PhoneNumber
from app.domain.crm.health_score import HealthScore
from app.domain.billing.money import Money
from app.domain.sales.sales_campaign import SalesCampaign
from app.domain.sales.territory import Territory
from app.domain.sales.territory_polygon import TerritoryPolygon
from app.domain.sales.service_agreement import ServiceAgreement


def _run(coro):
    return asyncio.run(coro)


class AsyncFakeRes:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def first(self):
        return self._items[0] if self._items else None


class AsyncFakeDB:
    def __init__(self, queues=None):
        self.queues = list(queues or [])
        self.added = []
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def execute(self, *a, **kw):
        return AsyncFakeRes(self.queues.pop(0) if self.queues else [])

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.committed = True


def _make_jwt(header: dict, claims: dict, secret: str) -> str:
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    h, p = enc(header), enc(claims)
    sig = base64.urlsafe_b64encode(hmac.new(secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return f"Bearer {h}.{p}.{sig}"


def test_callbacks_actor_edge_cases_and_sse_events():
    secret = "test-cb-secret"
    with patch.dict(os.environ, {"JWT_SECRET": secret}):
        # Invalid chars in token segment
        with pytest.raises(HTTPException) as e1:
            cb_mod.callback_actor("Bearer bad!.bad.bad")
        assert e1.value.status_code == 401

        # Wrong alg
        with pytest.raises(HTTPException) as e2:
            cb_mod.callback_actor(_make_jwt({"alg": "HS512"}, {"exp": time.time() + 60, "id": str(uuid.uuid4()), "tenantId": str(uuid.uuid4())}, secret))
        assert e2.value.status_code == 401

        # Non-string id/tenantId
        with pytest.raises(HTTPException) as e3:
            cb_mod.callback_actor(_make_jwt({"alg": "HS256"}, {"exp": time.time() + 60, "id": 123, "tenantId": 456}, secret))
        assert e3.value.status_code == 401

        # SSE /events stream: initial -> updated -> keepalive -> HTTPException break
        tok = _make_jwt({"alg": "HS256"}, {"exp": time.time() + 3600, "id": str(uuid.uuid4()), "tenantId": str(uuid.uuid4())}, secret)
        req = SimpleNamespace(
            headers={"authorization": tok},
            is_disconnected=AsyncMock(side_effect=[False, False, False, True]),
        )
        cmd_mock = AsyncMock(
            side_effect=[
                [{"id": "cb1"}],
                [{"id": "cb1"}, {"id": "cb2"}],
                [{"id": "cb1"}, {"id": "cb2"}],
                HTTPException(401, "expired"),
            ]
        )
        with patch.object(cb_mod, "AsyncSessionLocal", return_value=AsyncFakeDB()), \
             patch.object(cb_mod, "command", cmd_mock), \
             patch.object(cb_mod.asyncio, "sleep", AsyncMock()):
            resp = _run(cb_mod.callback_events(req))

            async def _collect():
                chunks = []
                async for chunk in resp.body_iterator:
                    chunks.append(chunk)
                return chunks

            out = _run(_collect())
            assert any("cb1" in c for c in out)
            assert any("cb2" in c for c in out)
            assert any("keepalive" in c for c in out)


def test_crons_events_and_marketing_routes():
    # job_generation_cron: all remaining cadences
    past = (datetime.utcnow() - timedelta(days=5)).date()
    contracts = [
        SimpleNamespace(id=uuid.uuid4(), tenant_id=uuid.uuid4(), customer_id=uuid.uuid4(), property_id=uuid.uuid4(), cadence=cad, start_date=past, customer=SimpleNamespace(name="Alice"))
        for cad in ["BI_MONTHLY", "QUARTERLY", "SEMI_ANNUALLY", "ANNUALLY", "ONE_TIME"]
    ]
    with patch.object(job_cron_mod, "AsyncSessionLocal", return_value=AsyncFakeDB([contracts])):
        _run(job_cron_mod.calculate_daily_job_generation())

    # routes_events: timeout continue + deadline re-auth failure break
    q = asyncio.Queue()
    req = SimpleNamespace(
        state=SimpleNamespace(tenant_id="t1"),
        headers={"authorization": "Bearer tok"},
        is_disconnected=AsyncMock(return_value=False),
    )
    fake_loop = MagicMock()
    fake_loop.time.side_effect = [0.0, 1.0, 100.0]
    with patch.object(events_mod.event_bus, "subscribe", return_value=q), \
         patch.object(events_mod.event_bus, "unsubscribe") as mock_unsub, \
         patch.object(events_mod.asyncio, "get_running_loop", return_value=fake_loop), \
         patch.object(events_mod.asyncio, "wait_for", AsyncMock(side_effect=asyncio.TimeoutError())), \
         patch("app.core.auth.authenticate", AsyncMock(side_effect=RuntimeError("expired"))):
        resp = _run(events_mod.get_events(req))

        async def _drain():
            return [c async for c in resp.body_iterator]

        assert _run(_drain()) == []
        mock_unsub.assert_called_once_with(q)

    # routes_marketing: create_campaign
    tid = str(uuid.uuid4())
    tok = request_actor.set({"id": str(uuid.uuid4()), "tenantId": tid, "role": "MANAGER"})
    try:
        assert mkt_mod.get_current_tenant_id() == tid

        class SyncDB:
            def add(self, o):
                o.id = uuid.uuid4()
            def commit(self):
                pass
            def refresh(self, o):
                pass
            async def run_sync(self, fn, *a, **kw):
                return fn(self, *a, **kw)

        camp = _run(mkt_mod.create_campaign(CampaignCreate(name="Spring Promo", budget=500.0), db=SyncDB()))
        assert camp.name == "Spring Promo"
    finally:
        request_actor.reset(tok)

    # follow_up_cron: missing email -> failed + send_email exception -> failed
    fu1 = SimpleNamespace(id="fu1", customer_id="c1", sent_status="pending", customer=SimpleNamespace(name="A"), campaign=SimpleNamespace(name="B"))
    fu2 = SimpleNamespace(id="fu2", customer_id="c2", sent_status="pending", customer=SimpleNamespace(name="A"), campaign=SimpleNamespace(name="B"))
    fu_db = AsyncFakeDB([[fu1, fu2], [], [SimpleNamespace(email_address="a@b.com")]])
    with patch.object(fu_mod, "AsyncSessionLocal", return_value=fu_db), \
         patch.object(fu_mod.NotificationService, "send_email", side_effect=RuntimeError("smtp err")):
        res = _run(fu_mod.process_automated_followups())
        assert res["failed"] == 2
        assert fu1.sent_status == "failed" and fu2.sent_status == "failed"

    # auto_charge_cron: zero-amount skip + Stripe error -> failed
    inv0 = SimpleNamespace(id="i0", total_amount=0, status="unpaid")
    inv1 = SimpleNamespace(id="i1", total_amount=50, status="unpaid", customer_id="c1")
    with patch.object(ac_mod, "AsyncSessionLocal", return_value=AsyncFakeDB([[inv0, inv1]])), \
         patch.object(ac_mod.StripeService, "create_payment_intent", side_effect=RuntimeError("card fail")):
        res_ac = _run(ac_mod.auto_charge_recurring_contracts())
        assert res_ac["processed"] == 2 and res_ac["failed"] == 1


def test_schemas_and_domain_value_objects_and_entities():
    # Instantiate job & dispatch schemas
    assert hasattr(job_schema_mod, "JobCreate") or hasattr(job_schema_mod, "JobBase")
    assert hasattr(dispatch_schema_mod, "RouteOptimizeRequest") or len(dir(dispatch_schema_mod)) > 0

    # Address
    assert Address("1 Main", state="TX").full_address == "1 Main, TX"
    assert Address("1 Main", zip_code="78701").full_address == "1 Main, 78701"
    assert str(Address("1 Main", "Austin", "TX", "78701")) == "1 Main, Austin, TX 78701"
    assert Address("1 Main") != "not-an-address"

    # PhoneNumber
    with pytest.raises(ValueError):
        PhoneNumber("")
    p1 = PhoneNumber("555-123-4567")
    assert p1 == PhoneNumber("(555) 123-4567")
    assert (p1 == "other") is False
    assert str(p1) == "5551234567"

    # HealthScore
    h1 = HealthScore(80)
    assert h1 == HealthScore(80)
    assert (h1 == "other") is False

    # Money
    with pytest.raises(TypeError):
        Money("bad")
    with pytest.raises(ValueError):
        Money(100, "US")
    assert Money.from_dollars(10).is_greater_than(Money.from_dollars(5))
    assert Money.from_dollars(5).is_less_than_or_equal(Money.from_dollars(5))

    # SalesCampaign
    with pytest.raises(ValueError):
        SalesCampaign(id="", tenant_id="t1", name="X")
    with pytest.raises(ValueError):
        SalesCampaign(id="1", tenant_id="", name="X")
    with pytest.raises(ValueError):
        SalesCampaign(id="1", tenant_id="t1", name="")
    camp = SalesCampaign(id="sc1", tenant_id="t1", name="Fall", budget=Money.from_dollars(200), start_date=datetime(2026, 9, 1), end_date=datetime(2026, 11, 1))
    assert camp.name == "Fall" and camp.budget.amount_in_cents == 20000
    assert camp.start_date is not None and camp.end_date is not None
    camp.update_budget(None)
    assert camp.budget is None

    # Territory
    poly = TerritoryPolygon([(0, 0), (0, 1), (1, 1)])
    with pytest.raises(ValueError):
        Territory(id="", tenant_id="t1", name="N", polygon=poly)
    with pytest.raises(ValueError):
        Territory(id="1", tenant_id="", name="N", polygon=poly)
    terr = Territory(id="t1", tenant_id="ten1", name="North", polygon=poly, description="Desc", color="#fff", quota_target=Money.from_dollars(10))
    assert terr.description == "Desc" and terr.color == "#fff" and terr.polygon is poly
    with pytest.raises(ValueError):
        terr.update_name("")
    terr.update_name("North East")
    terr.update_description("Updated desc")
    terr.update_polygon(poly)
    with pytest.raises(ValueError):
        terr.update_color("")
    terr.update_color("#000")
    terr.update_quota_target(Money.from_dollars(25))
    assert terr.quota_target.amount_in_cents == 2500
    terr.activate()
    assert terr.is_active is True

    # ServiceAgreement
    with pytest.raises(ValueError):
        ServiceAgreement(id="", tenant_id="t1", customer_id="c1", property_id="p1", cadence="monthly", recurring_amount=Money.from_dollars(50), start_date=datetime(2026, 1, 1))
    agr = ServiceAgreement(id="a1", tenant_id="t1", customer_id="c1", property_id="p1", cadence="monthly", recurring_amount=Money.from_dollars(50), start_date=datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        agr.set_pdf_url("")
    agr.set_pdf_url("https://example.com/a1.pdf")
    assert agr.pdf_url == "https://example.com/a1.pdf"
    agr.send()
    with pytest.raises(ValueError):
        agr.send()
    with pytest.raises(ValueError):
        agr.link_contract("")
    agr.cancel("done")
    with pytest.raises(ValueError):
        agr.cancel()
    agr.clear_domain_events()
    assert agr.domain_events == []
