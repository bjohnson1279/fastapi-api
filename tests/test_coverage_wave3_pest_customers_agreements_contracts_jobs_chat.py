import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.analytics.pest_risk_service import PestRiskService
from app.domains.crm import routes_customers as cust_mod
from app.domains.sales import routes_agreements as agr_mod
from app.domains.crm import routes_contracts as contract_mod
from app.domains.dispatch import routes_jobs as jobs_mod
from app.domains.comms import routes_chat as chat_mod
from app.schemas.contract import ContractCreate


class SyncFakeQuery:
    def __init__(self, db):
        self._db = db

    def filter(self, *a, **kw):
        return self

    def options(self, *a, **kw):
        return self

    def order_by(self, *a, **kw):
        return self

    def all(self):
        return self._db._pop()

    def first(self):
        val = self._db._pop()
        if isinstance(val, list):
            return val[0] if val else None
        return val


class SyncFakeDB:
    def __init__(self, results=None):
        self.results = list(results or [])
        self.added = []
        self.committed = False

    def _pop(self):
        return self.results.pop(0) if self.results else []

    def query(self, *a, **kw):
        return SyncFakeQuery(self)

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    async def run_sync(self, fn, *a, **kw):
        return fn(self, *a, **kw)


class AsyncFakeRes:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def first(self):
        return self._items[0] if self._items else None

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None

    def scalar_one(self):
        return self._items[0] if self._items else None


class AsyncFakeDB:
    def __init__(self, queues=None, fail=None):
        self.queues = list(queues or [])
        self.fail = fail
        self.added = []
        self.committed = False
        self.rolled_back = False

    async def execute(self, *a, **kw):
        if self.fail:
            raise self.fail
        return AsyncFakeRes(self.queues.pop(0) if self.queues else [])

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def rollback(self):
        self.rolled_back = True

    async def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()


def _run(coro):
    return asyncio.run(coro)


def test_pest_risk_service_all_branches_and_heatmap():
    tid = uuid.uuid4()
    pid = uuid.uuid4()
    prop = SimpleNamespace(id=pid, address="1 Main", lat=Decimal("39.7"), lng=Decimal("-89.6"))

    # Naive applied_at, 15 days ago (<=25), low humidity + cold temp, cockroach -> LOW/MEDIUM
    log1 = SimpleNamespace(
        applied_at=datetime.utcnow() - timedelta(days=15),
        chemical_name="Bifenthrin",
        target_pests=["Cockroach"],
    )
    cold_dry_climate = {
        "source": "mock",
        "temperature": 45.0,
        "relativeHumidity": 30.0,
        "precipitation": 0.0,
        "windSpeed": 5.0,
        "conditionSummary": "Clear",
    }
    with patch("app.domains.analytics.pest_risk_service.ClimateService.get_climate_data", AsyncMock(return_value=cold_dry_climate)):
        r1 = _run(PestRiskService.calculate_property_risk(pid, tid, AsyncFakeDB([[prop], [log1]])))
        assert r1["primaryTargetPest"] == "German Cockroaches"
        assert r1["riskLevel"] == "LOW"

    # 35 days ago (<=50), mild temp (51-84), rodent -> MEDIUM
    log2 = SimpleNamespace(
        applied_at=datetime.now(timezone.utc) - timedelta(days=35),
        chemical_name="Bait",
        target_pests=["Rodent"],
    )
    mild_climate = {
        "source": "mock",
        "temperature": 70.0,
        "relativeHumidity": 50.0,
        "precipitation": 0.0,
        "windSpeed": 5.0,
        "conditionSummary": "Mild",
    }
    with patch("app.domains.analytics.pest_risk_service.ClimateService.get_climate_data", AsyncMock(return_value=mild_climate)):
        r2 = _run(PestRiskService.calculate_property_risk(pid, tid, AsyncFakeDB([[prop], [log2]])))
        assert r2["primaryTargetPest"] == "Rodents (Mice/Rats)"

    # 60 days ago (<=75), wasp -> MEDIUM/HIGH
    log3 = SimpleNamespace(
        applied_at=datetime.now(timezone.utc) - timedelta(days=60),
        chemical_name="Spray",
        target_pests=["Wasp"],
    )
    with patch("app.domains.analytics.pest_risk_service.ClimateService.get_climate_data", AsyncMock(return_value=mild_climate)):
        r3 = _run(PestRiskService.calculate_property_risk(pid, tid, AsyncFakeDB([[prop], [log3]])))
        assert r3["primaryTargetPest"] == "Paper Wasps"

    # Heatmap with 1 cached score + 1 uncached property
    p2 = SimpleNamespace(id=uuid.uuid4(), address="2 Main", lat=None, lng=None)
    cached_score = SimpleNamespace(
        overall_risk_score=75,
        risk_level="HIGH",
        primary_target_pest="Ants",
        resurgence_probability=Decimal("70.5"),
        days_to_projected_resurgence=12,
        recommended_treatment="Spray",
        upsell_recommendation="Quarterly",
    )
    with patch.object(
        PestRiskService,
        "calculate_property_risk",
        AsyncMock(
            return_value={
                "lat": 39.8,
                "lng": -89.6,
                "overallRiskScore": 60,
                "riskLevel": "MEDIUM",
                "primaryTargetPest": "Ants",
                "resurgenceProbability": 56.0,
                "daysToProjectedResurgence": 20,
                "recommendedTreatment": "Booster",
                "upsellRecommendation": "Bundle",
            }
        ),
    ):
        hm = _run(PestRiskService.get_heatmap_data(tid, AsyncFakeDB([[prop, p2], [cached_score], []])))
        assert len(hm) == 2
        assert hm[0]["overallRiskScore"] == 75
        assert hm[1]["overallRiskScore"] == 60


def test_customers_agreements_contracts_and_jobs_routes():
    tid = str(uuid.uuid4())
    req = SimpleNamespace(state=SimpleNamespace(tenant_id=tid, user_role="MANAGER"), headers={"authorization": "Bearer tok"})

    # routes_customers: 360 timeline + preferences 404/200 + update_preferences 200/404
    cust_obj = SimpleNamespace(
        id=uuid.uuid4(),
        name="Alice",
        user=SimpleNamespace(email="alice@example.com"),
        properties=[SimpleNamespace(id=uuid.uuid4(), address="1 Main", city="Austin", state="TX", zip_code="78701")],
        contracts=[SimpleNamespace(id=uuid.uuid4(), cadence=SimpleNamespace(value="monthly"), status="active", recurring_amount=Decimal("99.0"))],
        jobs=[SimpleNamespace(id=uuid.uuid4(), status=SimpleNamespace(value="scheduled"), scheduled_start=datetime(2026, 6, 1), technician=SimpleNamespace(user_id="u2"))],
        phones=[SimpleNamespace(id=uuid.uuid4(), phone_number="5551234567", type="mobile", is_primary=True, receives_sms=True)],
        emails=[SimpleNamespace(id=uuid.uuid4(), email_address="alice@example.com", is_primary=True)],
        contact_logs=[SimpleNamespace(channel="SMS", direction="INBOUND", summary="Hi", chronological_timestamp=datetime(2026, 5, 1), user=SimpleNamespace(email="csr@e.com"))],
        internal_notes=[SimpleNamespace(note_text="VIP", is_pinned=True, created_at=datetime(2026, 5, 2), author=SimpleNamespace(email="mgr@e.com"))],
    )
    res360 = _run(cust_mod.get_customer_360(str(cust_obj.id), req, db=AsyncFakeDB([[cust_obj]])))
    assert len(res360["timeline"]) == 2
    assert res360["timeline"][0]["type"] == "note"

    with patch("app.domains.crm.routes_customers.GetCustomerProfileUseCase") as mock_prof:
        mock_prof.return_value.execute = AsyncMock(return_value=None)
        with pytest.raises(HTTPException) as e404:
            _run(cust_mod.get_customer_preferences("c1", req, db=SyncFakeDB()))
        assert e404.value.status_code == 404
        mock_prof.return_value.execute = AsyncMock(return_value={"preferences": {"sms": True}})
        assert _run(cust_mod.get_customer_preferences("c1", req, db=SyncFakeDB())) == {"sms": True}

    with patch("app.domains.crm.routes_customers.UpdateCustomerPreferencesUseCase") as mock_upd:
        mock_upd.return_value.execute = AsyncMock(return_value={"sms": False})
        assert _run(cust_mod.update_customer_preferences("c1", {"sms": False}, req, db=SyncFakeDB())) == {"sms": False}
        mock_upd.return_value.execute = AsyncMock(side_effect=ValueError("missing"))
        with pytest.raises(HTTPException) as eu404:
            _run(cust_mod.update_customer_preferences("c1", {}, req, db=SyncFakeDB()))
        assert eu404.value.status_code == 404

    # routes_agreements: generate, sign (200 + PDF + 400), download (404 + 200)
    ag_id = uuid.uuid4()
    ag_obj = SimpleNamespace(id=ag_id, pdf_path=None)
    with patch("app.domains.sales.routes_agreements.GenerateAgreementUseCase") as mock_gen:
        mock_gen.return_value.execute = AsyncMock(return_value=SimpleNamespace(id=ag_id))
        res_gen = _run(
            agr_mod.generate_agreement(
                uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "monthly", datetime(2026, 6, 1), 100.0, db=SyncFakeDB([ag_obj])
            )
        )
        assert res_gen.id == ag_id

    pdf_path = f"storage/pdfs/{ag_id}.pdf"
    try:
        with patch("app.domains.sales.routes_agreements.SignAgreementUseCase") as mock_sign:
            mock_sign.return_value.execute = AsyncMock(return_value={"contractId": "sc-1"})
            res_sign = _run(agr_mod.sign_agreement(ag_id, {"signatureSvg": "<svg/>", "name": "Alice"}, db=SyncFakeDB([ag_obj])))
            assert res_sign["contract_id"] == "sc-1"
            assert ag_obj.pdf_path == pdf_path

            mock_sign.return_value.execute = AsyncMock(side_effect=ValueError("already signed"))
            with pytest.raises(HTTPException) as es400:
                _run(agr_mod.sign_agreement(ag_id, {}, db=SyncFakeDB()))
            assert es400.value.status_code == 400

        with pytest.raises(HTTPException) as ed404:
            _run(agr_mod.download_agreement(ag_id, db=SyncFakeDB([None])))
        assert ed404.value.status_code == 404
        dl = _run(agr_mod.download_agreement(ag_id, db=SyncFakeDB([ag_obj])))
        assert dl.media_type == "application/pdf"
    finally:
        if os.path.exists(pdf_path):
            os.remove(pdf_path)

    # routes_contracts: create_contract 403, 404, 201
    c_in = ContractCreate(
        tenant_id=uuid.UUID(tid),
        customer_id=uuid.uuid4(),
        property_id=uuid.uuid4(),
        cadence="MONTHLY",
        start_date=datetime(2026, 6, 1).date(),
        recurring_amount=120.0,
    )
    tech_req = SimpleNamespace(state=SimpleNamespace(tenant_id=tid, user_role="TECHNICIAN"))
    with pytest.raises(HTTPException) as ec403:
        _run(contract_mod.create_contract(c_in, tech_req, db=AsyncFakeDB()))
    assert ec403.value.status_code == 403

    with pytest.raises(HTTPException) as ec404:
        _run(contract_mod.create_contract(c_in, req, db=AsyncFakeDB([[], []])))
    assert ec404.value.status_code == 404

    created_c = _run(contract_mod.create_contract(c_in, req, db=AsyncFakeDB([[c_in.customer_id], [c_in.property_id]])))
    assert str(created_c.tenant_id) == tid

    # routes_jobs: job_command error mapping, payload 400, create/update/clock/signature endpoints
    with patch("app.domains.dispatch.routes_jobs.callback_actor", return_value=(tid, str(uuid.uuid4()))):
        err = Exception("denied")
        err.sqlstate = "P0404"
        with pytest.raises(HTTPException) as ej404:
            _run(jobs_mod.job_command(req, AsyncFakeDB(fail=err), "get", {}))
        assert ej404.value.status_code == 404

        bad_payload_req = SimpleNamespace(json=AsyncMock(return_value=["not-a-dict"]))
        with pytest.raises(HTTPException) as ep400:
            _run(jobs_mod.payload(bad_payload_req))
        assert ep400.value.status_code == 400

        ok_req = SimpleNamespace(headers={"authorization": "Bearer tok"}, json=AsyncMock(return_value={"status": "scheduled"}))
        assert _run(jobs_mod.create_job(ok_req, db=AsyncFakeDB([[{"id": "j1"}]]))) == {"id": "j1"}
        assert _run(jobs_mod.update_job("j1", ok_req, db=AsyncFakeDB([[{"id": "j1"}]]))) == {"id": "j1"}
        assert _run(jobs_mod.clock_in_job("j1", ok_req, db=AsyncFakeDB([[{"id": "j1"}]]))) == {"id": "j1"}
        assert _run(jobs_mod.clock_out_job("j1", ok_req, db=AsyncFakeDB([[{"id": "j1"}]]))) == {"id": "j1"}
        assert _run(jobs_mod.record_job_signature("j1", ok_req, db=AsyncFakeDB([[{"signed": True}]]))) == {"signed": True}
        assert _run(jobs_mod.get_job_signature("j1", ok_req, db=AsyncFakeDB([[{"signed": True}]]))) == {"signed": True}


def test_chat_routes_send_message_and_update_conversation():
    tid = uuid.UUID("22222222-2222-4222-8222-222222222222")
    uid = uuid.UUID("11111111-1111-4111-8111-111111111111")
    req = SimpleNamespace(state=SimpleNamespace(tenant_id=str(tid), user_id=str(uid)))

    # send_message: 404, 400 empty, 200 CSR reopening RESOLVED conv
    msg_req = chat_mod.SendMessageRequest(sender_type="CSR", sender_id=uid, message_text="Hello!")
    with pytest.raises(HTTPException) as e404:
        _run(chat_mod.send_message(uuid.uuid4(), msg_req, request=req, db=SyncFakeDB([None])))
    assert e404.value.status_code == 404

    conv = SimpleNamespace(
        id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        customer=SimpleNamespace(name="Alice"),
        status="RESOLVED",
        assigned_csr_id=None,
        last_message_at=None,
        subject="Old",
    )
    with pytest.raises(HTTPException) as e400:
        _run(chat_mod.send_message(conv.id, chat_mod.SendMessageRequest(sender_type="CSR", message_text="   "), request=req, db=SyncFakeDB([conv])))
    assert e400.value.status_code == 400

    with patch.object(chat_mod.event_bus, "broadcast_sync") as mock_bcast:
        sent = _run(chat_mod.send_message(conv.id, msg_req, request=req, db=SyncFakeDB([conv])))
        assert sent["messageText"] == "Hello!"
        assert conv.status == "OPEN"
        assert conv.assigned_csr_id == uid
        assert mock_bcast.call_count == 1

    # update_conversation: 404 conv, 404 assignee, 200 full update
    upd_req = chat_mod.UpdateConversationRequest(status="RESOLVED", assigned_csr_id=uid, subject="Closed")
    with pytest.raises(HTTPException) as eu404:
        _run(chat_mod.update_conversation(conv.id, upd_req, request=req, db=SyncFakeDB([None])))
    assert eu404.value.status_code == 404

    with pytest.raises(HTTPException) as ea404:
        _run(chat_mod.update_conversation(conv.id, upd_req, request=req, db=SyncFakeDB([conv, None])))
    assert ea404.value.status_code == 404

    with patch.object(chat_mod.event_bus, "broadcast_sync") as mock_bcast2:
        updated = _run(chat_mod.update_conversation(conv.id, upd_req, request=req, db=SyncFakeDB([conv, SimpleNamespace(id=uid)])))
        assert updated["status"] == "RESOLVED"
        assert updated["subject"] == "Closed"
        assert mock_bcast2.call_count == 1
