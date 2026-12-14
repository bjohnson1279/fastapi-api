from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import pytest

from app.domains.comms.pre_visit_cron import generate_pre_visit_notifications
from app.domains.dispatch.job_generation_cron import calculate_daily_job_generation
from app.domains.crm.health_score_cron import calculate_nightly_health_scores
from app.domains.billing.auto_charge_cron import auto_charge_recurring_contracts
from app.domains.sales.follow_up_cron import process_automated_followups
from app.domains.dispatch.inventory_cron import process_low_stock_inventory
from app.main import process_notification_queue


def _mock_result(items):
    scalars = MagicMock()
    scalars.all.return_value = items
    scalars.first.return_value = items[0] if items else None
    res = MagicMock()
    res.scalars.return_value = scalars
    return res


def _mock_session_cm(db):
    cm = AsyncMock()
    cm.__aenter__.return_value = db
    cm.__aexit__.return_value = None
    return cm


@pytest.mark.asyncio
async def test_pre_visit_cron_queues_sms_for_upcoming_job():
    job = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        scheduled_start=datetime.utcnow() + timedelta(hours=48, minutes=30),
    )
    customer = SimpleNamespace(id=job.customer_id, phone="+15551234567", email="c@example.com")

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(side_effect=[_mock_result([job]), _mock_result([]), _mock_result([customer])])

    with patch("app.domains.comms.pre_visit_cron.AsyncSessionLocal", return_value=_mock_session_cm(db)):
        await generate_pre_visit_notifications()

    assert db.add.call_count == 1
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_job_generation_cron_creates_job_and_email_notification():
    contract = SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        customer_id=uuid4(),
        property_id=uuid4(),
        cadence="MONTHLY",
        start_date=(datetime.utcnow() - timedelta(days=15)).date(),
        customer=SimpleNamespace(name="Alice"),
    )

    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.execute = AsyncMock(
        side_effect=[
            _mock_result([contract]),
            _mock_result([]),
            _mock_result([SimpleNamespace(email_address="alice@example.com")]),
        ]
    )

    with patch("app.domains.dispatch.job_generation_cron.AsyncSessionLocal", return_value=_mock_session_cm(db)):
        await calculate_daily_job_generation()

    assert db.add.call_count == 2
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_nightly_health_score_cron_invokes_service():
    db = AsyncMock()
    with patch("app.domains.crm.health_score_cron.AsyncSessionLocal", return_value=_mock_session_cm(db)):
        with patch("app.domains.crm.health_score_cron.HealthScoreService.calculate_for_all_customers", new_callable=AsyncMock) as mock_calc:
            await calculate_nightly_health_scores()
    mock_calc.assert_awaited_once_with(db)


@pytest.mark.asyncio
async def test_auto_charge_recurring_contracts_runs():
    inv = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        total_amount=140.0,
        status="unpaid",
    )
    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(return_value=_mock_result([inv]))

    with patch("app.domains.billing.auto_charge_cron.AsyncSessionLocal", return_value=_mock_session_cm(db)), patch(
        "app.domains.billing.auto_charge_cron.StripeService.create_payment_intent",
        return_value={"id": "pi_auto_1"},
    ):
        summary = await auto_charge_recurring_contracts()

    assert summary == {"processed": 1, "succeeded": 1, "failed": 0}
    assert inv.status == "paid"
    assert db.add.call_count == 1
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_process_notification_queue_dispatches_all_channels_and_handles_failure():
    n_sms = SimpleNamespace(id=uuid4(), channel="SMS", contact_target="+15551111", message_content="Hi", status="pending", processed_at=None, error_log=None)
    n_voice = SimpleNamespace(id=uuid4(), channel="VOICE", contact_target="+15552222", message_content="Call", status="pending", processed_at=None, error_log=None)
    n_email = SimpleNamespace(id=uuid4(), channel="EMAIL", contact_target="a@b.com", message_content="Body", status="pending", processed_at=None, error_log=None)

    db = AsyncMock()
    db.execute = AsyncMock(return_value=_mock_result([n_sms, n_voice, n_email]))

    mock_svc = MagicMock()
    mock_svc.send_email.side_effect = RuntimeError("SMTP error")

    with patch("app.domains.comms.consent_service.channel_allowed", new=AsyncMock(return_value=True)), patch("app.main.AsyncSessionLocal", return_value=_mock_session_cm(db)):
        with patch("app.domains.comms.notification_service.NotificationService", return_value=mock_svc):
            await process_notification_queue()

    assert n_sms.status == "completed"
    assert n_voice.status == "completed"
    assert n_email.status == "failed"
    assert "SMTP error" in n_email.error_log


@pytest.mark.asyncio
async def test_follow_up_and_inventory_crons_run():
    fu = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        sent_status="pending",
        customer=SimpleNamespace(name="Alice"),
        campaign=SimpleNamespace(name="Spring"),
    )
    email_row = SimpleNamespace(email_address="alice@example.com")
    db1 = AsyncMock()
    db1.execute = AsyncMock(side_effect=[_mock_result([fu]), _mock_result([email_row])])
    mock_svc = MagicMock()
    with patch("app.domains.sales.follow_up_cron.channel_allowed", new=AsyncMock(return_value=True)), patch("app.domains.sales.follow_up_cron.AsyncSessionLocal", return_value=_mock_session_cm(db1)), patch(
        "app.domains.sales.follow_up_cron.NotificationService", return_value=mock_svc
    ):
        res_fu = await process_automated_followups()
    assert res_fu == {"processed": 1, "sent": 1, "failed": 0}
    assert fu.sent_status == "sent"

    low_item = SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        name="Termidor",
        sku="TRM-1",
        quantity=2,
        minimum_threshold=5,
    )
    admin = SimpleNamespace(email="admin@example.com")
    db2 = AsyncMock()
    db2.add = MagicMock()
    db2.execute = AsyncMock(side_effect=[_mock_result([low_item]), _mock_result([]), _mock_result([admin])])
    with patch("app.domains.dispatch.inventory_cron.AsyncSessionLocal", return_value=_mock_session_cm(db2)), patch(
        "app.domains.dispatch.inventory_cron.NotificationService", return_value=mock_svc
    ):
        res_inv = await process_low_stock_inventory()
    assert res_inv == {"checked": 1, "low_stock": 1, "drafted_pos": 1}
    assert db2.add.call_count == 1
