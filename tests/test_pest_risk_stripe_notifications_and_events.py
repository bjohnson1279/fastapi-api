from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from app.domains.analytics.pest_risk_service import PestRiskService
from app.domains.billing import stripe_service as stripe_mod
from app.domains.billing.stripe_service import StripeService
from app.domains.comms.notification_service import NotificationService
from app.domains.comms.event_bus import EventBus


def test_pest_risk_seasonal_vectors():
    assert PestRiskService.get_seasonal_vector(4)["vector"] == "SPRING_EMERGENCE"
    assert PestRiskService.get_seasonal_vector(7)["vector"] == "SUMMER_PEAK"
    assert PestRiskService.get_seasonal_vector(10)["vector"] == "FALL_NESTING"
    assert PestRiskService.get_seasonal_vector(1)["vector"] == "WINTER_DORMANCY"


@pytest.mark.asyncio
async def test_pest_risk_calculate_property_risk_and_missing():
    prop_id = uuid4()
    tenant_id = uuid4()

    missing_res = MagicMock()
    missing_res.scalar_one_or_none.return_value = None
    db_missing = AsyncMock()
    db_missing.execute = AsyncMock(return_value=missing_res)
    with pytest.raises(ValueError, match="not found"):
        await PestRiskService.calculate_property_risk(prop_id, tenant_id, db_missing)

    prop_res = MagicMock()
    prop_res.scalar_one_or_none.return_value = SimpleNamespace(
        id=prop_id, address="100 Oak St", lat=34.05, lng=-118.24
    )
    chem_scalars = MagicMock()
    chem_scalars.first.return_value = SimpleNamespace(
        applied_at=datetime.now(timezone.utc) - timedelta(days=80),
        chemical_name="Termidor SC",
        target_pests=["Subterranean Termites"],
    )
    chem_res = MagicMock()
    chem_res.scalars.return_value = chem_scalars

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(side_effect=[prop_res, chem_res])

    fake_climate = {
        "temperature": 90.0,
        "relativeHumidity": 76.0,
        "precipitation": 0.35,
        "windSpeed": 10.0,
        "conditionSummary": "Rain",
        "source": "open-meteo",
    }
    with patch("app.domains.analytics.pest_risk_service.ClimateService.get_climate_data", new_callable=AsyncMock, return_value=fake_climate):
        result = await PestRiskService.calculate_property_risk(prop_id, tenant_id, db)

    assert result["propertyId"] == str(prop_id)
    assert result["overallRiskScore"] >= 70
    assert result["riskLevel"] in ("HIGH", "CRITICAL")
    db.add.assert_called_once()
    db.commit.assert_awaited_once()


def test_stripe_service_operations():
    mock_stripe = MagicMock()
    mock_stripe.Customer.create.return_value = {"id": "cus_1"}
    mock_stripe.PaymentIntent.create.return_value = {"id": "pi_1"}
    mock_stripe.Webhook.construct_event.return_value = {"type": "payment_intent.succeeded"}
    mock_stripe.PaymentMethod.list.return_value = SimpleNamespace(data=[SimpleNamespace(id="pm_1")])

    with patch.object(stripe_mod, "stripe", mock_stripe):
        assert StripeService.create_customer("a@b.com", "Alice")["id"] == "cus_1"
        assert StripeService.create_payment_intent(1500, "usd", "cus_1")["id"] == "pi_1"
        assert StripeService.construct_event(b"{}", "sig")["type"] == "payment_intent.succeeded"
        assert StripeService.charge_customer("cus_1", 2500)["id"] == "pi_1"

        mock_stripe.PaymentMethod.list.return_value = SimpleNamespace(data=[])
        with pytest.raises(ValueError, match="No payment methods found"):
            StripeService.charge_customer("cus_empty", 1000)


def test_stripe_webhook_route(client: TestClient):
    r_missing = client.post("/api/v1/webhooks/stripe/stripe/webhook", content=b"{}")
    assert r_missing.status_code == 400

    with patch.object(StripeService, "construct_event", side_effect=ValueError("Invalid sig")):
        r_bad = client.post(
            "/api/v1/webhooks/stripe/stripe/webhook",
            content=b"{}",
            headers={"stripe-signature": "bad"},
        )
    assert r_bad.status_code == 400

    with patch.object(
        StripeService,
        "construct_event",
        return_value={"type": "payment_intent.succeeded", "data": {"object": {"id": "pi_1"}}},
    ):
        r_ok = client.post(
            "/api/v1/webhooks/stripe/stripe/webhook",
            content=b"{}",
            headers={"stripe-signature": "good"},
        )
    assert r_ok.status_code == 200
    assert r_ok.json() == {"status": "success"}


def test_notification_service_sms_robocall_and_email():
    mock_twilio = MagicMock()
    mock_twilio.messages.create.return_value = SimpleNamespace(sid="SM123")
    mock_twilio.calls.create.return_value = SimpleNamespace(sid="CA456")

    mock_smtp = MagicMock()
    mock_smtp.__enter__.return_value = mock_smtp
    mock_smtp.__exit__.return_value = None

    with patch("app.domains.comms.notification_service.Client", return_value=mock_twilio):
        with patch("app.domains.comms.notification_service.smtplib.SMTP", return_value=mock_smtp):
            svc = NotificationService()
            assert svc.send_sms("+15551234", "Hello") == {"success": True, "messageId": "SM123"}
            assert svc.send_robocall("+15551234", "Reminder") == {"success": True, "callId": "CA456"}
            assert svc.send_email("a@b.com", "Subj", "Body", "<p>Body</p>") == {"success": True}
            mock_smtp.sendmail.assert_called_once()


@pytest.mark.asyncio
async def test_event_bus_tenant_isolation():
    bus = EventBus()
    with pytest.raises(ValueError, match="verified tenant"):
        bus.subscribe("")

    q_a = bus.subscribe("tenant-a")
    q_b = bus.subscribe("tenant-b")

    await bus.broadcast("job_updated", {"id": "j-1"}, tenant_id="tenant-a")
    assert not q_a.empty()
    assert q_b.empty()
    assert "job_updated" in q_a.get_nowait()

    bus.unsubscribe(q_a)
    await bus.broadcast("job_updated", {"id": "j-2"}, tenant_id="tenant-a")
    assert q_a.empty()
