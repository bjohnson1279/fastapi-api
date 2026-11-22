from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from app.domain.billing.money import Money
from app.domain.billing.quote import Quote
from app.domain.billing.invoice import Invoice
from app.domain.billing.payment import Payment
from app.domain.crm.customer import Customer
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.health_score import HealthScore
from app.domain.sales.service_agreement import ServiceAgreement
from app.domain.sales.agreement_signature import AgreementSignature
from app.domain.sales.territory import Territory
from app.domain.sales.territory_polygon import TerritoryPolygon
from app.infrastructure.billing.sqlalchemy_repositories import (
    SqlAlchemyQuoteRepository,
    SqlAlchemyInvoiceRepository,
    SqlAlchemyPaymentRepository,
)
from app.infrastructure.crm.sqlalchemy_customer_repository import SqlAlchemyCustomerRepository
from app.infrastructure.sales.sqlalchemy_sales_repositories import (
    SqlAlchemyServiceAgreementRepository,
    SqlAlchemyTerritoryRepository,
)
from app.models.all_models import (
    Customer as DbCustomer,
    CustomerHealthScore as DbCustomerHealthScore,
)
from app.models._generated import NotificationPreference as DbNotificationPreference


class _ChainQuery:
    def __init__(self, first_val=None, all_val=None):
        self._first = first_val
        self._all = all_val if all_val is not None else []

    def filter(self, *args, **kwargs):
        return self

    def join(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self._first

    def all(self):
        return self._all


class _FakeSession:
    def __init__(self, query_map=None):
        self.query_map = query_map or {}
        self.added = []
        self.committed = 0

    def query(self, model):
        val = self.query_map.get(model)
        if callable(val):
            return val()
        if isinstance(val, _ChainQuery):
            return val
        return _ChainQuery(first_val=val, all_val=[val] if val is not None else [])

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed += 1


# ---------------------------------------------------------------------------
# Billing SQLAlchemy Repositories
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sqlalchemy_quote_repository_crud():
    now = datetime.now(timezone.utc)
    row = SimpleNamespace(
        id="q-1",
        customer_id="c-1",
        property_id="p-1",
        total_amount=250.5,
        status=SimpleNamespace(value="draft"),
        created_at=now,
    )
    db = MagicMock()
    db.query.return_value = _ChainQuery(first_val=row, all_val=[row])

    repo = SqlAlchemyQuoteRepository(db)
    found = await repo.find_by_id("q-1", tenant_id="t-1")
    assert found is not None
    assert found.id == "q-1"
    assert found.total_amount.to_dollars() == 250.5
    assert found.status == "draft"

    all_quotes = await repo.find_all(tenant_id="t-1", customer_id="c-1")
    assert len(all_quotes) == 1

    # Save existing (update)
    found.accept()
    await repo.save(found)
    assert row.status == "accepted"
    assert db.commit.called

    # Save new (insert) and not-found
    db.query.return_value = _ChainQuery(first_val=None, all_val=[])
    assert await repo.find_by_id("missing") is None
    new_quote = Quote(
        id="q-2",
        tenant_id="t-1",
        customer_id="c-1",
        property_id="p-1",
        total_amount=Money.from_dollars(100),
        status="draft",
    )
    await repo.save(new_quote)
    assert db.add.called


@pytest.mark.asyncio
async def test_sqlalchemy_invoice_repository_crud():
    row = SimpleNamespace(
        id="inv-1",
        job_id="j-1",
        total_amount=300.0,
        status="UNPAID",
        payments=[
            SimpleNamespace(amount=100.0, status="completed"),
            SimpleNamespace(amount=50.0, status="failed"),
        ],
    )
    db = MagicMock()
    db.query.return_value = _ChainQuery(first_val=row, all_val=[row])

    repo = SqlAlchemyInvoiceRepository(db)
    found = await repo.find_by_id("inv-1", tenant_id="t-1")
    assert found is not None
    assert found.paid_amount.to_dollars() == 100.0
    assert found.status == "unpaid"

    by_job = await repo.find_by_job_id("j-1", tenant_id="t-1")
    assert by_job is not None and by_job.job_id == "j-1"

    outstanding = await repo.find_outstanding(tenant_id="t-1")
    assert len(outstanding) == 1

    all_invs = await repo.find_all(tenant_id="t-1")
    assert len(all_invs) == 1

    # Update existing
    await repo.save(found)
    assert db.commit.called

    # Insert new & not-found branches
    db.query.return_value = _ChainQuery(first_val=None, all_val=[])
    assert await repo.find_by_id("missing") is None
    assert await repo.find_by_job_id("missing") is None
    new_inv = Invoice(
        id="inv-2",
        tenant_id="t-1",
        customer_id="c-1",
        job_id="j-2",
        total_amount=Money.from_dollars(75),
        status="unpaid",
    )
    await repo.save(new_inv)
    assert db.add.called


@pytest.mark.asyncio
async def test_sqlalchemy_payment_repository_save_and_find_all():
    row = SimpleNamespace(
        id="pmt-1",
        invoice_id="inv-1",
        customer_id="c-1",
        amount=120.0,
        method="card",
        status="completed",
        external_transaction_id="ch_123",
    )
    db = MagicMock()
    db.query.return_value = _ChainQuery(all_val=[row])

    repo = SqlAlchemyPaymentRepository(db)
    pmt = Payment(
        id="pmt-1",
        tenant_id="t-1",
        customer_id="c-1",
        amount=Money.from_dollars(120.0),
        method="card",
        status="completed",
        invoice_id="inv-1",
        external_transaction_id="ch_123",
    )
    await repo.save(pmt)
    assert db.add.called
    assert db.commit.called

    results = await repo.find_all(tenant_id="t-1", customer_id="c-1")
    assert len(results) == 1
    assert results[0].external_transaction_id == "ch_123"


# ---------------------------------------------------------------------------
# CRM SQLAlchemy Repository
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sqlalchemy_customer_repository_find_and_save():
    now = datetime.now(timezone.utc)
    db_cust_row = SimpleNamespace(
        id="c-1",
        name="Alice Smith",
        user_id="u-1",
        user=SimpleNamespace(tenant_id="t-1", email="alice@example.com"),
        phones=[SimpleNamespace(phone_number="+15551234567")],
        properties=[
            SimpleNamespace(
                id="p-1",
                address="123 Main St",
                city="Austin",
                state="TX",
                zip_code="78701",
            )
        ],
        created_at=now,
    )
    db_pref_row = SimpleNamespace(
        customer_id="c-1",
        sms_enabled=True,
        email_enabled=False,
        voice_enabled=False,
        push_enabled=True,
        opt_out_timestamp=None,
    )
    db_hs_row = SimpleNamespace(
        customer_id="c-1",
        score=88,
        factors={"payments": 10},
        calculated_at=now,
    )

    session = _FakeSession(
        query_map={
            DbCustomer: _ChainQuery(first_val=db_cust_row, all_val=[db_cust_row]),
            DbNotificationPreference: _ChainQuery(first_val=db_pref_row),
            DbCustomerHealthScore: _ChainQuery(first_val=db_hs_row),
        }
    )
    repo = SqlAlchemyCustomerRepository(session)

    found = await repo.find_by_id("c-1", tenant_id="t-1")
    assert found is not None
    assert found.name == "Alice Smith"
    assert found.email is not None and found.email.value == "alice@example.com"
    assert len(found.properties) == 1
    assert found.health_score is not None and found.health_score.score == 88

    all_customers = await repo.find_all(tenant_id="t-1")
    assert len(all_customers) == 1

    # Update existing customer + existing prefs + health score
    found._name = "Alice Updated"
    await repo.save(found)
    assert db_cust_row.name == "Alice Updated"
    assert session.committed == 1

    # Insert new customer + new prefs + not-found
    empty_session = _FakeSession(
        query_map={
            DbCustomer: _ChainQuery(first_val=None, all_val=[]),
            DbNotificationPreference: _ChainQuery(first_val=None),
            DbCustomerHealthScore: _ChainQuery(first_val=None),
        }
    )
    empty_repo = SqlAlchemyCustomerRepository(empty_session)
    assert await empty_repo.find_by_id("missing") is None

    new_cust = Customer(
        id="c-2",
        tenant_id="t-1",
        name="Bob Jones",
        user_id="u-2",
        preferences=CommunicationPreferences(sms_enabled=True, email_enabled=True),
        health_score=HealthScore(score=75, factors={}, calculated_at=now),
    )
    await empty_repo.save(new_cust)
    assert len(empty_session.added) == 3  # DbCustomer + DbNotificationPreference + DbCustomerHealthScore
    assert empty_session.committed == 1


# ---------------------------------------------------------------------------
# Sales SQLAlchemy Repositories
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sqlalchemy_service_agreement_repository_crud():
    now = datetime.now(timezone.utc)
    row = SimpleNamespace(
        id="ag-1",
        tenant_id="t-1",
        customer_id="c-1",
        property_id="p-1",
        cadence="monthly",
        recurring_amount=99.0,
        start_date=now,
        status="SIGNED",
        signature_data={"signatureSvg": "<svg/>", "name": "Alice"},
        signature_svg="<svg/>",
        signed_at=now,
        pdf_url="/pdfs/ag-1.pdf",
        pdf_path="/pdfs/ag-1.pdf",
        contract_id="con-1",
        created_at=now,
    )
    db = MagicMock()
    db.query.return_value = _ChainQuery(first_val=row, all_val=[row])

    repo = SqlAlchemyServiceAgreementRepository(db)
    found = await repo.find_by_id("ag-1", tenant_id="t-1")
    assert found is not None
    assert found.status == "signed"
    assert found.signature is not None and found.signature.signer_name == "Alice"

    all_ag = await repo.find_all(tenant_id="t-1", customer_id="c-1")
    assert len(all_ag) == 1

    # Update existing
    await repo.save(found)
    assert db.commit.called

    # Insert new & not-found
    db.query.return_value = _ChainQuery(first_val=None, all_val=[])
    assert await repo.find_by_id("missing") is None
    new_ag = ServiceAgreement(
        id="ag-2",
        tenant_id="t-1",
        customer_id="c-1",
        property_id="p-1",
        cadence="quarterly",
        recurring_amount=Money.from_dollars(150),
        start_date=now,
        status="draft",
        signature=AgreementSignature(signature_svg="<svg/>", signer_name="Bob", signed_at=now),
    )
    await repo.save(new_ag)
    assert db.add.called


@pytest.mark.asyncio
async def test_sqlalchemy_territory_repository_crud():
    now = datetime.now(timezone.utc)
    row = SimpleNamespace(
        id="terr-1",
        tenant_id="t-1",
        name="North Zone",
        description="North sector",
        assigned_rep_id="rep-1",
        color="#3b82f6",
        polygon_coordinates='[{"lat": 30.0, "lng": -97.0}, {"lat": 30.1, "lng": -97.0}, {"lat": 30.1, "lng": -97.1}]',
        quota_target=50000.0,
        is_active=True,
        created_at=now,
    )
    db = MagicMock()
    db.query.return_value = _ChainQuery(first_val=row, all_val=[row])

    repo = SqlAlchemyTerritoryRepository(db)
    found = await repo.find_by_id("terr-1", tenant_id="t-1")
    assert found is not None
    assert found.name == "North Zone"
    assert found.quota_target.to_dollars() == 50000.0

    all_terr = await repo.find_all(tenant_id="t-1")
    assert len(all_terr) == 1

    # Update existing
    await repo.save(found)
    assert db.commit.called

    # Insert new & not-found
    db.query.return_value = _ChainQuery(first_val=None, all_val=[])
    assert await repo.find_by_id("missing") is None
    new_terr = Territory(
        id="terr-2",
        tenant_id="t-1",
        name="South Zone",
        polygon=TerritoryPolygon([(30.0, -97.0), (30.1, -97.0), (30.1, -97.1)]),
        quota_target=Money.from_dollars(25000),
    )
    await repo.save(new_terr)
    assert db.add.called
