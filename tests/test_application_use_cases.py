from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
import pytest

from app.domain.billing.money import Money
from app.domain.crm.address import Address
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.customer import Customer
from app.domain.crm.email_address import EmailAddress
from app.domain.crm.phone_number import PhoneNumber
from app.domain.crm.property import Property
from app.domain.sales.service_agreement import ServiceAgreement

from app.application.billing.use_cases import (
    AcceptQuoteUseCase,
    RecordPaymentUseCase,
    GetFinancialReportUseCase,
)
from app.application.crm.use_cases import (
    GetCustomerListUseCase,
    GetCustomerProfileUseCase,
    UpdateCustomerPreferencesUseCase,
    CalculateCustomerHealthScoreUseCase,
)
from app.application.sales.use_cases import (
    GenerateAgreementUseCase,
    SignAgreementUseCase,
    GetTerritoriesUseCase,
)


def _make_customer():
    prop = Property("prop-1", "c-1", Address("100 Main St", "Austin", "TX", "78701"))
    return Customer(
        id="c-1",
        tenant_id="t-1",
        name="Alice Customer",
        email=EmailAddress("alice@example.com"),
        phone=PhoneNumber("+15551234567"),
        properties=[prop],
        preferences=CommunicationPreferences(sms_enabled=True, email_enabled=True),
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


@pytest.mark.asyncio
async def test_billing_use_cases_accept_quote_record_payment_and_report():
    fake_quote = SimpleNamespace(
        id="q-1",
        tenant_id="t-1",
        customer_id="c-1",
        property_id="p-1",
        status="sent",
        total_amount=Money.from_dollars(250),
        accepted_at=None,
    )

    def _accept():
        fake_quote.status = "accepted"
        fake_quote.accepted_at = datetime(2026, 11, 22, tzinfo=timezone.utc)

    fake_quote.accept = _accept

    quote_repo = MagicMock()
    quote_repo.find_by_id = AsyncMock(side_effect=[fake_quote, None])
    quote_repo.save = AsyncMock()
    db = MagicMock()

    uc = AcceptQuoteUseCase(quote_repo, db)
    res = await uc.execute("q-1", "t-1")
    assert res["quote"]["status"] == "accepted"
    assert res["quote"]["totalAmount"] == 250.0
    db.add.assert_called_once()
    db.commit.assert_called_once()

    with pytest.raises(ValueError, match="not found"):
        await uc.execute("missing", "t-1")

    # RecordPaymentUseCase
    fake_invoice = SimpleNamespace(
        id="inv-1", status="unpaid", remaining_balance=Money.from_dollars(200)
    )

    def _apply(money):
        fake_invoice.remaining_balance = Money.from_dollars(0)
        fake_invoice.status = "paid"

    fake_invoice.apply_payment = _apply
    inv_repo = MagicMock()
    inv_repo.find_by_id = AsyncMock(side_effect=[fake_invoice, None])
    inv_repo.save = AsyncMock()
    pay_repo = MagicMock()
    pay_repo.save = AsyncMock()

    pay_uc = RecordPaymentUseCase(inv_repo, pay_repo)
    pay_res = await pay_uc.execute("c-1", 200.0, "credit_card", "inv-1", "t-1")
    assert pay_res["amount"] == 200.0
    assert pay_res["invoice"]["status"] == "paid"

    with pytest.raises(ValueError, match="not found"):
        await pay_uc.execute("c-1", 50.0, "cash", "missing", "t-1")

    # GetFinancialReportUseCase
    q_contracts = MagicMock()
    q_contracts.filter.return_value.all.return_value = [
        SimpleNamespace(cadence="MONTHLY", recurring_amount=100),
        SimpleNamespace(cadence="QUARTERLY", recurring_amount=300),
    ]
    q_comms = MagicMock()
    q_comms.all.return_value = [SimpleNamespace(amount=45), SimpleNamespace(amount=55)]
    q_invs = MagicMock()
    q_invs.all.return_value = [
        SimpleNamespace(id="inv-1", status="unpaid", total_amount=150),
        SimpleNamespace(id="inv-2", status="paid", total_amount=200),
    ]
    report_db = MagicMock()
    report_db.query.side_effect = [q_contracts, q_comms, q_invs]

    report = GetFinancialReportUseCase(report_db).execute()
    assert report["mrr"] == 200.0
    assert report["arr"] == 2400.0
    assert report["totalCommissions"] == 100.0


@pytest.mark.asyncio
async def test_crm_use_cases_list_profile_preferences_and_health_score():
    cust = _make_customer()
    mock_repo = MagicMock()
    mock_repo.find_all = AsyncMock(return_value=[cust])
    mock_repo.find_by_id = AsyncMock(return_value=cust)
    mock_repo.save = AsyncMock()

    list_uc = GetCustomerListUseCase(MagicMock())
    list_uc.repo = mock_repo
    items = await list_uc.execute("t-1")
    assert len(items) == 1
    assert items[0]["email"] == "alice@example.com"

    prof_uc = GetCustomerProfileUseCase(MagicMock())
    prof_uc.repo = mock_repo
    prof = await prof_uc.execute("c-1", "t-1")
    assert prof["name"] == "Alice Customer"
    assert prof["properties"][0]["city"] == "Austin"

    prefs_uc = UpdateCustomerPreferencesUseCase(MagicMock())
    prefs_uc.repo = mock_repo
    prefs_res = await prefs_uc.execute("c-1", "t-1", {"smsEnabled": False})
    assert prefs_res["smsEnabled"] is False

    hs_uc = CalculateCustomerHealthScoreUseCase(MagicMock())
    hs_uc.repo = mock_repo
    hs_res = await hs_uc.execute("c-1", "t-1", 0, True, True, 1.0)
    assert hs_res["score"] == 100
    assert hs_res["riskLevel"] == "low"


@pytest.mark.asyncio
async def test_sales_use_cases_generate_sign_and_get_territories():
    agr_repo = MagicMock()
    agr_repo.save = AsyncMock()

    gen_uc = GenerateAgreementUseCase(MagicMock())
    gen_uc.repo = agr_repo
    agr = await gen_uc.execute("t-1", "c-1", "p-1", "MONTHLY", 149.0, datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert agr.status == "draft"
    agr_repo.save.assert_awaited_once()

    sign_db = MagicMock()
    sign_uc = SignAgreementUseCase(sign_db)
    sign_uc.repo = MagicMock()
    sign_uc.repo.find_by_id = AsyncMock(side_effect=[agr, None])
    sign_uc.repo.save = AsyncMock()

    signed = await sign_uc.execute(agr.id, "<svg>sig</svg>", "Alice")
    assert signed["status"] == "signed"
    assert sign_db.add.call_count == 2

    with pytest.raises(ValueError, match="not found"):
        await sign_uc.execute("missing", "<svg/>")

    # GetTerritoriesUseCase
    t_row = SimpleNamespace(
        id=uuid4(),
        name="North Zone",
        description="Suburbs",
        color="#3b82f6",
        assigned_rep_id=None,
        quota_target=10000,
        polygon_coordinates=[],
        is_active=True,
    )
    q_terr = MagicMock()
    q_terr.filter.return_value.order_by.return_value.all.return_value = [t_row]
    q_pins = MagicMock()
    q_pins.filter.return_value.all.return_value = [
        SimpleNamespace(status="PITCHED", is_do_not_knock=False),
        SimpleNamespace(status="SOLD", is_do_not_knock=False),
    ]
    q_dnk = MagicMock()
    q_dnk.filter.return_value.count.return_value = 1

    terr_db = MagicMock()
    terr_db.query.side_effect = [q_terr, q_pins, q_dnk]
    terr_uc = GetTerritoriesUseCase(terr_db)
    territories = await terr_uc.execute("t-1")
    assert len(territories) == 1
    assert territories[0]["stats"]["totalPins"] == 2
