import asyncio
import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.infrastructure.crm.sqlalchemy_customer_repository import SqlAlchemyCustomerRepository
from app.infrastructure.sales.sqlalchemy_sales_repositories import (
    SqlAlchemyServiceAgreementRepository,
    SqlAlchemyTerritoryRepository,
)
from app.domains.crm import routes_properties as prop_mod
from app.application.crm.use_cases import (
    GetCustomerProfileUseCase,
    UpdateCustomerPreferencesUseCase,
    CalculateCustomerHealthScoreUseCase,
)
from app.domain.billing.invoice import Invoice
from app.domain.billing.payment import Payment
from app.domain.billing.quote import Quote
from app.domain.billing.money import Money
from app.domain.crm.customer import Customer
from app.domain.crm.property import Property
from app.domain.crm.address import Address
from app.domain.crm.email_address import EmailAddress
from app.domain.sales.geo_coordinate import GeoCoordinate
from app.domain.sales.agreement_signature import AgreementSignature
from app.domain.sales.service_agreement import ServiceAgreement
from app.domain.sales.territory_polygon import TerritoryPolygon
from app.domains.crm import (
    routes_catalog,
    routes_commercial,
    routes_devices,
    routes_inspections,
    routes_playbooks,
    routes_profitability,
    routes_recurring,
)


def _run(coro):
    return asyncio.run(coro)


class FakeQuery:
    def __init__(self, db):
        self._db = db

    def filter(self, *a, **kw):
        return self

    def join(self, *a, **kw):
        return self

    def order_by(self, *a, **kw):
        return self

    def first(self):
        return self._db._pop()

    def all(self):
        val = self._db._pop()
        return val if isinstance(val, list) else ([] if val is None else [val])


class FakeDB:
    def __init__(self, results=None):
        self.results = list(results or [])
        self.added = []
        self.committed = False

    def _pop(self):
        return self.results.pop(0) if self.results else None

    def query(self, *a, **kw):
        return FakeQuery(self)

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True


def test_sqlalchemy_customer_and_sales_repository_edge_cases():
    # CustomerRepo _map_to_domain: invalid user.email, fallback row.emails (1 invalid + 1 valid),
    # invalid phone, invalid property address
    db = FakeDB([None, None])
    repo = SqlAlchemyCustomerRepository(db)
    row = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name="Bob",
        user=SimpleNamespace(tenant_id=uuid.uuid4(), email="not-an-email"),
        emails=[],
        phones=[SimpleNamespace(phone_number="123")],
        properties=[SimpleNamespace(id=uuid.uuid4(), address="", city="", state="", zip_code="")],
        created_at=datetime(2026, 1, 1),
    )
    cust1 = repo._map_to_domain(row)
    assert cust1.email is None and cust1.phone is None and cust1.properties == []

    # Fallback row.emails when user.email is None
    db2 = FakeDB([None, None])
    repo2 = SqlAlchemyCustomerRepository(db2)
    row2 = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        name="Carol",
        user=SimpleNamespace(tenant_id=uuid.uuid4(), email=None),
        emails=[SimpleNamespace(email_address="bad"), SimpleNamespace(email_address="carol@example.com")],
        phones=[],
        properties=[],
        created_at=datetime(2026, 1, 1),
    )
    cust2 = repo2._map_to_domain(row2)
    assert cust2.email.value == "carol@example.com"

    # Sales repos: ServiceAgreement _map_to_domain with signature_svg + Territory _map_to_domain with invalid JSON coords
    ag_repo = SqlAlchemyServiceAgreementRepository(FakeDB())
    ag_row = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        property_id=uuid.uuid4(),
        cadence="monthly",
        recurring_amount=100,
        start_date=datetime(2026, 6, 1),
        status="signed",
        signature_data=None,
        signature_svg="<svg/>",
        signed_at=datetime(2026, 5, 1),
        pdf_url=None,
        pdf_path="/tmp/a.pdf",
        contract_id=None,
        created_at=datetime(2026, 1, 1),
    )
    ag = ag_repo._map_to_domain(ag_row)
    assert ag.signature.signature_svg == "<svg/>"

    terr_repo = SqlAlchemyTerritoryRepository(FakeDB())
    terr_row = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        name="West",
        polygon_coordinates="{invalid-json",
        description=None,
        assigned_rep_id=None,
        color="#3b82f6",
        quota_target=0,
        is_active=True,
        created_at=datetime(2026, 1, 1),
    )
    terr = terr_repo._map_to_domain(terr_row)
    assert terr.name == "West" and len(terr.polygon.coordinates) == 3


def test_routes_properties_crm_usecases_and_domain_guards():
    # _serialize_photo + get_property_photos without query attr + upload_property_photo bad tags & 500
    photo_obj = SimpleNamespace(id="ph1", property_id="p1", job_id="j1", url="/u/1.jpg", caption="cap", tags={"a": 1}, uploaded_at=datetime(2026, 1, 1))
    ser = prop_mod._serialize_photo(photo_obj)
    assert ser["id"] == "ph1" and ser["job_id"] == "j1"

    assert _run(prop_mod.get_property_photos("p1", db=SimpleNamespace())) == []

    bad_file = SimpleNamespace(filename="x.jpg", read=AsyncMock(side_effect=RuntimeError("disk full")))
    with pytest.raises(HTTPException) as e500:
        _run(prop_mod.upload_property_photo("p1", photo=bad_file, tags="{bad", db=FakeDB()))
    assert e500.value.status_code == 500

    # CRM use cases: missing customer branches
    empty_db = FakeDB([None, None, None])
    assert _run(GetCustomerProfileUseCase(empty_db).execute("missing", "t1")) is None
    with pytest.raises(ValueError):
        _run(UpdateCustomerPreferencesUseCase(empty_db).execute("missing", "t1", {}))
    with pytest.raises(ValueError):
        _run(CalculateCustomerHealthScoreUseCase(empty_db).execute("missing", "t1", 0, True, True, 1.0))

    # Invoice, Quote, Customer, EmailAddress, GeoCoordinate remaining guards
    inv = Invoice("i1", "t1", "c1", "j1", Money.from_dollars(100))
    with pytest.raises(ValueError):
        inv.apply_payment(Money.zero())
    inv.apply_payment(Money.from_dollars(100))
    assert len(inv.domain_events) == 1
    inv.clear_domain_events()
    assert inv.domain_events == []

    with pytest.raises(ValueError):
        Quote("q0", "t1", "c1", "p1", Money(-5))
    q = Quote("q1", "t1", "c1", "p1", Money.from_dollars(50))
    q.accept()
    q.clear_domain_events()
    assert q.domain_events == []
    with pytest.raises(ValueError):
        q.reject()

    c = Customer("c1", "t1", "Alice")
    c.update_name("Alicia")
    assert c.name == "Alicia"
    c.add_property(Property("p1", "c1", Address("1 Main")))
    assert len(c.properties) == 1
    c.clear_domain_events()
    assert c.domain_events == []

    em = EmailAddress("a@b.com")
    assert (em == "other") is False and str(em) == "a@b.com"

    g = GeoCoordinate(10.0, 20.0)
    assert (g == "other") is False and str(g) == "(10.0, 20.0)"

    # Payment zero amount, AgreementSignature.to_dict, Money currency mismatch, TerritoryPolygon guards, ServiceAgreement guards
    with pytest.raises(ValueError):
        Payment("p1", "t1", "c1", Money.zero(), "card")

    with pytest.raises(ValueError):
        AgreementSignature("")
    sig = AgreementSignature("<svg/>", "Alice")
    assert sig.signature_svg == "<svg/>"

    with pytest.raises(ValueError):
        Money(100, "USD").add(Money(100, "EUR"))
    assert Money(100, "USD").equals(Money(100, "USD"))

    poly = TerritoryPolygon([GeoCoordinate(0, 0), {"lat": 0, "lng": 1}, (1, 1)])
    assert len(poly.coordinates) == 3
    with pytest.raises(ValueError):
        TerritoryPolygon([GeoCoordinate(0, 0), (0, 1), "bad"])

    for kwargs in [
        dict(id="a1", tenant_id="", customer_id="c1", property_id="p1", cadence="monthly"),
        dict(id="a1", tenant_id="t1", customer_id="", property_id="p1", cadence="monthly"),
        dict(id="a1", tenant_id="t1", customer_id="c1", property_id="", cadence="monthly"),
        dict(id="a1", tenant_id="t1", customer_id="c1", property_id="p1", cadence=""),
    ]:
        with pytest.raises(ValueError):
            ServiceAgreement(**kwargs, recurring_amount=Money.from_dollars(50), start_date=datetime(2026, 1, 1))
    agr = ServiceAgreement(id="a1", tenant_id="t1", customer_id="c1", property_id="p1", cadence="monthly", recurring_amount=Money.from_dollars(50), start_date=datetime(2026, 1, 1))
    agr.link_contract("sc-99")
    assert agr.contract_id == "sc-99"


def test_all_7_crm_canonical_route_endpoint_wrappers():
    mods = [
        routes_catalog,
        routes_commercial,
        routes_devices,
        routes_inspections,
        routes_playbooks,
        routes_profitability,
        routes_recurring,
    ]
    fake_req = SimpleNamespace(headers={}, method="GET", query_params={}, path_params={})
    fake_resp = SimpleNamespace(headers={})
    for mod in mods:
        fn = mod.router.routes[0].endpoint
        with patch.object(mod, "command", AsyncMock(return_value={"items": []})):
            import inspect
            sig = inspect.signature(fn)
            if "response" in sig.parameters:
                out = _run(fn(fake_req, fake_resp, db=SimpleNamespace()))
            else:
                out = _run(fn(fake_req, db=SimpleNamespace()))
            assert out == {"items": []}
