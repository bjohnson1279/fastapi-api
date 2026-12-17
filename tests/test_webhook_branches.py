"""Branches of the public Twilio and Stripe webhooks that the happy-path tests skip."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("found", [0, 1, 2])
def test_twilio_sms_from_unmatched_sender_logs_nothing(client: TestClient, mock_db_session, found):
    """Unknown phone, phone without customer, or customer without user: reply with empty TwiML."""
    cust_id, user_id = uuid4(), uuid4()
    rows = [[SimpleNamespace(customer_id=cust_id)], [SimpleNamespace(id=cust_id, user_id=user_id)]]
    for row in rows[:found]:
        mock_db_session.queue_result(row)
    for _ in range(3 - found):
        mock_db_session.queue_result([])

    with patch("app.domains.comms.event_bus.event_bus.broadcast", new_callable=AsyncMock) as broadcast:
        res = client.post("/api/webhooks/twilio/sms", data={"From": "+15550000000", "Body": "hello"})

    assert res.status_code == 200
    assert "<Response" in res.text
    assert mock_db_session.added == []
    broadcast.assert_not_awaited()


def test_twilio_voice_gather_rejects_bad_signature(client: TestClient, monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "real-token")
    res = client.post(
        "/api/webhooks/twilio/voice-gather",
        data={"Digits": "1"},
        headers={"X-Twilio-Signature": "forged"},
    )
    assert res.status_code == 403


def test_stripe_webhook_acknowledges_unhandled_event_types(client: TestClient):
    with patch(
        "app.domains.billing.routes_stripe_webhook.StripeService.construct_event",
        return_value={"type": "customer.created", "data": {"object": {}}},
    ):
        res = client.post("/api/v1/webhooks/stripe", content=b"{}", headers={"stripe-signature": "t=1,v1=ok"})
    assert res.status_code == 200
    assert res.json() == {"status": "success"}
