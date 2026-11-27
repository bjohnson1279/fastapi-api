import asyncio
import hashlib
import os
import tempfile
import uuid
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core import auth as auth_mod
from app.core.database import request_actor
from app.domains.dispatch import routes_inventory as inv_mod
from app.domains.billing import routes as billing_mod
from app.domains.hr import routes as hr_mod
from app.schemas.inventory import InventoryItemCreate
from app.schemas.finance import QuoteCreate, PaymentCreate, ErpSyncRequest


class SyncFakeQuery:
    def __init__(self, db):
        self._db = db

    def filter(self, *a, **kw):
        return self

    def options(self, *a, **kw):
        return self

    def order_by(self, *a, **kw):
        return self

    def offset(self, *a, **kw):
        return self

    def limit(self, *a, **kw):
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
        self.rolled_back = False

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

    def rollback(self):
        self.rolled_back = True

    def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    async def run_sync(self, fn, *a, **kw):
        return fn(self, *a, **kw)


def _run(coro):
    return asyncio.run(coro)


def test_inventory_routes_full_coverage():
    tid = uuid.UUID("22222222-2222-4222-8222-222222222222")
    tok = request_actor.set({"id": str(uuid.uuid4()), "tenantId": str(tid), "role": "MANAGER"})
    try:
        assert inv_mod.get_current_tenant_id() == str(tid)

        item_obj = SimpleNamespace(
            id=uuid.uuid4(),
            tenant_id=tid,
            name="Bifenthrin",
            sku="BIF-1",
            quantity=10,
            minimum_threshold=8,
            unit_cost=Decimal("15.00"),
            location="Bay A",
        )
        db = SyncFakeDB([[item_obj]])
        assert len(_run(inv_mod.read_inventory_items(skip=0, limit=10, db=db))) == 1

        db2 = SyncFakeDB()
        created = _run(
            inv_mod.create_inventory_item(
                InventoryItemCreate(name="Bait", sku="B-1", quantity=5, minimum_threshold=2, unit_cost=9.5, location="Bay B"),
                db=db2,
            )
        )
        assert created.name == "Bait"
        assert db2.committed

        # Patch quantity: 404 + 200
        with pytest.raises(HTTPException) as exc:
            _run(inv_mod.update_inventory_quantity(uuid.uuid4(), {"quantityDelta": 5}, db=SyncFakeDB([None])))
        assert exc.value.status_code == 404

        db3 = SyncFakeDB([item_obj])
        updated = _run(inv_mod.update_inventory_quantity(item_obj.id, {"quantityDelta": 5}, db=db3))
        assert updated.quantity == 15

        # Purchase orders list & create
        po_obj = SimpleNamespace(id=uuid.uuid4(), item_id=item_obj.id, quantity=20, status="draft")
        assert len(_run(inv_mod.get_purchase_orders(db=SyncFakeDB([[po_obj]])))) == 1
        po_created = _run(inv_mod.create_purchase_order({"itemId": str(item_obj.id), "quantity": 12}, db=SyncFakeDB()))
        assert po_created.quantity == 12

        # Chemical logs: 400 missing fields
        with pytest.raises(HTTPException) as exc400:
            _run(inv_mod.record_chemical_application({"jobId": str(uuid.uuid4())}, db=SyncFakeDB()))
        assert exc400.value.status_code == 400

        # Chemical logs: inventory_item_id + low stock auto-PO created
        low_item = SimpleNamespace(id=uuid.uuid4(), tenant_id=tid, name="Termidor", quantity=5, minimum_threshold=8)
        db_chem = SyncFakeDB([low_item, None])
        res = _run(
            inv_mod.record_chemical_application(
                {
                    "jobId": str(uuid.uuid4()),
                    "technicianId": str(uuid.uuid4()),
                    "chemicalName": "Termidor",
                    "quantityUsed": 2,
                    "unit": "oz",
                    "targetPests": ["Termites"],
                    "inventoryItemId": str(low_item.id),
                    "epaRegistrationNo": "EPA-123",
                },
                db=db_chem,
            )
        )
        assert res["autoPoCreated"] is True
        assert res["updatedInventory"]["quantity"] == 3

        # Chemical logs: match by chemical_name (no inventoryItemId)
        named_item = SimpleNamespace(id=uuid.uuid4(), tenant_id=tid, name="Spray", quantity=50, minimum_threshold=5)
        db_chem2 = SyncFakeDB([named_item])
        res2 = _run(
            inv_mod.record_chemical_application(
                {
                    "jobId": str(uuid.uuid4()),
                    "technicianId": str(uuid.uuid4()),
                    "chemicalName": "Spray",
                    "quantityUsed": 1,
                    "unit": "oz",
                },
                db=db_chem2,
            )
        )
        assert res2["autoPoCreated"] is False
        assert res2["updatedInventory"]["quantity"] == 49

        # Chemical logs: unexpected exception -> rollback + 500
        bad_db = SyncFakeDB()
        bad_db.commit = MagicMock(side_effect=RuntimeError("db down"))
        with pytest.raises(HTTPException) as exc500:
            _run(
                inv_mod.record_chemical_application(
                    {
                        "jobId": str(uuid.uuid4()),
                        "technicianId": str(uuid.uuid4()),
                        "chemicalName": "Spray",
                        "quantityUsed": 1,
                        "unit": "oz",
                    },
                    db=bad_db,
                )
            )
        assert exc500.value.status_code == 500
        assert bad_db.rolled_back

        # EPA compliance report: with date filters + logs + exception
        log_row = SimpleNamespace(
            id=uuid.uuid4(),
            job_id=uuid.uuid4(),
            technician_id=uuid.uuid4(),
            chemical_name="Termidor",
            epa_registration_no="EPA-123",
            quantity_used=Decimal("3.5"),
            unit="oz",
            target_pests=["Termites", "Ants"],
            applied_at=datetime(2026, 5, 1, 10, 0, 0),
            photo_url=None,
        )
        rep = _run(
            inv_mod.get_epa_compliance_report(
                start_date="2026-01-01", end_date="2026-12-31", db=SyncFakeDB([[log_row]])
            )
        )
        assert rep["totalApplications"] == 1
        assert rep["chemicalSummary"][0]["totalQuantityUsed"] == 3.5

        with pytest.raises(HTTPException) as exc_epa:
            _run(inv_mod.get_epa_compliance_report(start_date="bad-date", end_date=None, db=SyncFakeDB()))
        assert exc_epa.value.status_code == 500
    finally:
        request_actor.reset(tok)


def test_billing_routes_full_coverage():
    # Financial report success + 500
    with patch("app.domains.billing.routes.GetFinancialReportUseCase") as mock_uc:
        mock_uc.return_value.execute.return_value = {"mrr": 1000}
        assert _run(billing_mod.get_financial_report(db=SyncFakeDB())) == {"mrr": 1000}
        mock_uc.return_value.execute.side_effect = RuntimeError("fail")
        with pytest.raises(HTTPException) as e:
            _run(billing_mod.get_financial_report(db=SyncFakeDB()))
        assert e.value.status_code == 500

    # Invoices list, create (with job + error), mark paid (404 + 200)
    inv_obj = SimpleNamespace(id=uuid.uuid4(), status="unpaid")
    assert len(_run(billing_mod.get_invoices(db=SyncFakeDB([[inv_obj]])))) == 1

    job_obj = SimpleNamespace(id=uuid.uuid4(), status="completed")
    db_inv = SyncFakeDB([job_obj])
    created_inv = _run(billing_mod.create_invoice({"jobId": str(job_obj.id), "totalAmount": 250}, db=db_inv))
    assert job_obj.status == "invoiced"
    assert created_inv.status == "unpaid"

    bad_db = SyncFakeDB()
    with pytest.raises(HTTPException) as e_inv:
        _run(billing_mod.create_invoice({}, db=bad_db))
    assert e_inv.value.status_code == 500
    assert bad_db.rolled_back

    with pytest.raises(HTTPException) as e404:
        _run(billing_mod.mark_invoice_paid(uuid.uuid4(), db=SyncFakeDB([None])))
    assert e404.value.status_code == 404

    paid = _run(billing_mod.mark_invoice_paid(inv_obj.id, db=SyncFakeDB([inv_obj])))
    assert paid.status == "paid"

    # Quotes list, create, accept (200, 404 ValueError, 500 Exception)
    q_obj = SimpleNamespace(id=uuid.uuid4(), status="draft")
    assert len(_run(billing_mod.get_quotes(db=SyncFakeDB([[q_obj]])))) == 1
    q_new = _run(
        billing_mod.create_quote(
            QuoteCreate(customer_id=uuid.uuid4(), property_id=uuid.uuid4(), total_amount=199.0),
            db=SyncFakeDB(),
        )
    )
    assert q_new.total_amount == 199.0

    with patch("app.domains.billing.routes.AcceptQuoteUseCase") as mock_acc:
        mock_acc.return_value.execute = AsyncMock(return_value={"status": "accepted"})
        assert _run(billing_mod.accept_quote(q_obj.id, db=SyncFakeDB([q_obj]))) is q_obj

        mock_acc.return_value.execute = AsyncMock(side_effect=ValueError("not found"))
        with pytest.raises(HTTPException) as e_q404:
            _run(billing_mod.accept_quote(q_obj.id, db=SyncFakeDB()))
        assert e_q404.value.status_code == 404

        mock_acc.return_value.execute = AsyncMock(side_effect=RuntimeError("boom"))
        with pytest.raises(HTTPException) as e_q500:
            _run(billing_mod.accept_quote(q_obj.id, db=SyncFakeDB()))
        assert e_q500.value.status_code == 500

    # Record payment (201, 400 ValueError, 500 Exception)
    pay_req = PaymentCreate(customer_id=uuid.uuid4(), invoice_id=uuid.uuid4(), amount=100.0, method="card")
    pay_obj = SimpleNamespace(id=uuid.uuid4(), amount=100.0)
    with patch("app.domains.billing.routes.RecordPaymentUseCase") as mock_pay:
        mock_pay.return_value.execute = AsyncMock(return_value={"id": str(pay_obj.id)})
        assert _run(billing_mod.record_payment(pay_req, db=SyncFakeDB([pay_obj]))) is pay_obj

        mock_pay.return_value.execute = AsyncMock(side_effect=ValueError("bad amount"))
        with pytest.raises(HTTPException) as e_p400:
            _run(billing_mod.record_payment(pay_req, db=SyncFakeDB()))
        assert e_p400.value.status_code == 400

        mock_pay.return_value.execute = AsyncMock(side_effect=RuntimeError("boom"))
        with pytest.raises(HTTPException) as e_p500:
            _run(billing_mod.record_payment(pay_req, db=SyncFakeDB()))
        assert e_p500.value.status_code == 500

    # ERP sync
    erp_log = _run(
        billing_mod.trigger_erp_sync(
            ErpSyncRequest(provider="quickbooks", resource_type="INVOICE", resource_id=str(uuid.uuid4())),
            db=SyncFakeDB(),
        )
    )
    assert erp_log.status == "success"


def test_hr_routes_full_coverage():
    tid = "22222222-2222-4222-8222-222222222222"
    req = SimpleNamespace(state=SimpleNamespace(tenant_id=tid))

    class AsyncFakeRes:
        def __init__(self, items):
            self._items = items

        def scalars(self):
            return self

        def all(self):
            return self._items

        def first(self):
            return self._items[0] if self._items else None

        def scalar_one_or_none(self):
            return self._items[0] if self._items else None

    class AsyncFakeDB:
        def __init__(self, queues):
            self.queues = list(queues)
            self.added = []
            self.committed = False

        async def execute(self, *a, **kw):
            return AsyncFakeRes(self.queues.pop(0) if self.queues else [])

        def add(self, obj):
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            self.added.append(obj)

        async def commit(self):
            self.committed = True

        async def refresh(self, obj):
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()

    # assign_certification: 404 + 200
    with pytest.raises(HTTPException) as e404:
        _run(hr_mod.assign_certification(req, user_id="u1", course_id="c1", db=AsyncFakeDB([[], []])))
    assert e404.value.status_code == 404

    res_cert = _run(hr_mod.assign_certification(req, user_id="u1", course_id="c1", db=AsyncFakeDB([["u1"], ["c1"]])))
    assert res_cert["status"] == "active"

    # get_onboarding_tasks
    task_row = SimpleNamespace(
        id=uuid.uuid4(),
        checklist=SimpleNamespace(task_name="I-9", requires_document=True),
        status="pending",
        completed_at=None,
        documents=[SimpleNamespace(id=uuid.uuid4(), document_type="ID", file_path="/tmp/id.pdf")],
    )
    tasks = _run(hr_mod.get_onboarding_tasks("u1", req, db=AsyncFakeDB([[task_row]])))
    assert tasks[0]["taskName"] == "I-9"

    # upload_document: user 404, task 404, success with task completion
    fake_file = SimpleNamespace(filename="license.pdf", read=AsyncMock(return_value=b"%PDF-1.4"))
    with pytest.raises(HTTPException) as e_u404:
        _run(hr_mod.upload_document(req, user_id="u1", task_id=None, document_type="ID", document=fake_file, db=AsyncFakeDB([[]])))
    assert e_u404.value.status_code == 404

    with pytest.raises(HTTPException) as e_t404:
        _run(hr_mod.upload_document(req, user_id="u1", task_id="t1", document_type="ID", document=fake_file, db=AsyncFakeDB([["u1"], []])))
    assert e_t404.value.status_code == 404

    real_task = SimpleNamespace(id="t1", status="pending", completed_at=None)
    up_db = AsyncFakeDB([["u1"], ["t1"], [real_task]])
    up_res = _run(hr_mod.upload_document(req, user_id="u1", task_id="t1", document_type="ID", document=fake_file, db=up_db))
    assert up_res["success"] is True
    assert real_task.status == "completed"
    uploaded_path = up_db.added[0].file_path

    try:
        # download_document: invalid UUID 404, missing doc 404, outside root 404, valid 200 FileResponse
        with pytest.raises(HTTPException) as e_bad_id:
            _run(hr_mod.download_document("not-a-uuid", req, db=AsyncFakeDB([])))
        assert e_bad_id.value.status_code == 404

        with pytest.raises(HTTPException) as e_missing:
            _run(hr_mod.download_document(str(uuid.uuid4()), req, db=AsyncFakeDB([[]])))
        assert e_missing.value.status_code == 404

        with pytest.raises(HTTPException) as e_outside:
            _run(hr_mod.download_document(str(uuid.uuid4()), req, db=AsyncFakeDB([[SimpleNamespace(file_path="/etc/passwd")]])))
        assert e_outside.value.status_code == 404

        dl_res = _run(hr_mod.download_document(str(uuid.uuid4()), req, db=AsyncFakeDB([[SimpleNamespace(file_path=uploaded_path)]])))
        assert dl_res.headers["Cache-Control"] == "no-store"
    finally:
        if os.path.exists(uploaded_path):
            os.remove(uploaded_path)


def test_core_auth_verify_password_me_and_login_flows():
    # verify_password: legacy scrypt + invalid format
    salt = "0123456789abcdef0123456789abcdef"
    scrypt_hash = "scrypt:" + salt + ":" + hashlib.scrypt(b"Pass123!", salt=salt.encode(), n=16384, r=8, p=1, dklen=64).hex()
    assert auth_mod.verify_password("Pass123!", scrypt_hash) is True
    assert auth_mod.verify_password("Wrong!", scrypt_hash) is False
    assert auth_mod.verify_password("Pass123!", "invalid_format") is False

    # /me endpoint
    me_req = SimpleNamespace(state=SimpleNamespace(actor={"id": "u1", "role": "MANAGER"}))
    me_res = _run(auth_mod.me(me_req))
    assert me_res.headers["Cache-Control"] == "no-store"

    # login: missing JWT_SECRET -> 503
    fake_req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), json=AsyncMock(return_value={"email": "a@b.com", "password": "Pass123!"}))
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JWT_SECRET", None)
        with pytest.raises(HTTPException) as e_no_sec:
            _run(auth_mod.login(fake_req))
        assert e_no_sec.value.status_code == 503

    # login: rate limit 429, redis error 503, invalid json 400, bad body 400, invalid creds 401, scrypt upgrade 200
    fake_redis = MagicMock()
    fake_redis.aclose = AsyncMock()

    with patch.dict(os.environ, {"JWT_SECRET": "unit-test-secret"}), patch("redis.asyncio.Redis.from_url", return_value=fake_redis):
        fake_redis.eval = AsyncMock(return_value=11)
        with pytest.raises(HTTPException) as e_429:
            _run(auth_mod.login(fake_req))
        assert e_429.value.status_code == 429

        fake_redis.eval = AsyncMock(side_effect=RuntimeError("redis down"))
        with pytest.raises(HTTPException) as e_r503:
            _run(auth_mod.login(fake_req))
        assert e_r503.value.status_code == 503

        fake_redis.eval = AsyncMock(return_value=1)
        bad_json_req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), json=AsyncMock(side_effect=ValueError("bad")))
        with pytest.raises(HTTPException) as e_400a:
            _run(auth_mod.login(bad_json_req))
        assert e_400a.value.status_code == 400

        bad_body_req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), json=AsyncMock(return_value={"email": 123}))
        with pytest.raises(HTTPException) as e_400b:
            _run(auth_mod.login(bad_body_req))
        assert e_400b.value.status_code == 400

        # Invalid creds -> 401
        class FakeAuthDB:
            def __init__(self, row):
                self._row = row
                self.committed = False

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                pass

            async def execute(self, *a, **kw):
                res = MagicMock()
                res.mappings.return_value.first.return_value = self._row
                return res

            async def commit(self):
                self.committed = True

        with patch("app.core.auth.AuthSessionLocal", return_value=FakeAuthDB(None)):
            with pytest.raises(HTTPException) as e_401:
                _run(auth_mod.login(fake_req))
            assert e_401.value.status_code == 401

        # Valid login with legacy scrypt hash -> upgrades hash to pbkdf2 & returns JWT
        valid_row = {
            "id": uuid.uuid4(),
            "tenant_id": uuid.uuid4(),
            "role": "MANAGER",
            "email": "mgr@example.com",
            "password_hash": scrypt_hash,
        }
        auth_db = FakeAuthDB(valid_row)
        with patch("app.core.auth.AuthSessionLocal", return_value=auth_db):
            login_res = _run(auth_mod.login(fake_req))
            assert login_res.status_code == 200
            assert auth_db.committed is True
