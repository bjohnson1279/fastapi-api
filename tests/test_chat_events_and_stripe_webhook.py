import asyncio
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.main import app, process_notification_queue
from app.domains.comms.routes_events import get_events
from app.domains.comms.event_bus import event_bus


# ---------------------------------------------------------------------------
# Live Chat Routes (/api/v1/comms/chat)
# ---------------------------------------------------------------------------

def test_chat_list_conversations_and_canned_responses(client, mock_db_session):
    mock_db = mock_db_session
    now = datetime.now(timezone.utc)
    conv_id = uuid.uuid4()
    tenant_id = uuid.UUID("11111111-1111-1111-1111-111111111111")
    cust_id = uuid.uuid4()

    conv = SimpleNamespace(
        id=conv_id,
        tenant_id=tenant_id,
        customer_id=cust_id,
        customer=SimpleNamespace(id=cust_id, name="Jane Doe"),
        assigned_csr_id=None,
        assigned_csr=None,
        status="OPEN",
        subject="Billing Question",
        last_message_at=now,
        created_at=now,
    )
    msg = SimpleNamespace(
        id=uuid.uuid4(),
        sender_type="CUSTOMER",
        message_text="Need invoice copy",
        created_at=now,
    )
    canned = SimpleNamespace(
        id=uuid.uuid4(),
        shortcut="/thanks",
        title="Thank You",
        category="GENERAL",
        content="Thanks for reaching out!",
    )

    from app.models.all_models import ChatConversation, ChatMessage, CannedResponse

    class _Query:
        def __init__(self, model):
            self.model = model

        def filter(self, *a, **kw):
            return self

        def options(self, *a, **kw):
            return self

        def order_by(self, *a, **kw):
            return self

        def all(self):
            if self.model is ChatConversation:
                return [conv]
            if self.model is CannedResponse:
                return [canned]
            return []

        def first(self):
            if self.model is ChatMessage:
                return msg
            return None

        def count(self):
            return 2

    mock_db.query = lambda model: _Query(model)

    resp = client.get("/api/v1/comms/chat/conversations?status=OPEN")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["subject"] == "Billing Question"
    assert data[0]["unreadCount"] == 2
    assert data[0]["lastMessage"]["messageText"] == "Need invoice copy"

    resp2 = client.get("/api/v1/comms/chat/canned-responses")
    assert resp2.status_code == 200
    assert resp2.json()[0]["shortcut"] == "/thanks"


def test_chat_get_and_update_conversation_not_found(client, mock_db_session):
    mock_db = mock_db_session
    cid = str(uuid.uuid4())
    assert client.get(f"/api/v1/comms/chat/conversations/{cid}").status_code == 404
    assert client.patch(f"/api/v1/comms/chat/conversations/{cid}", json={"status": "RESOLVED"}).status_code == 404
    assert (
        client.post(
            f"/api/v1/comms/chat/conversations/{cid}/messages",
            json={"message_text": "Hello"},
        ).status_code
        == 404
    )


def test_chat_create_canned_response_prepends_slash(client, mock_db_session):
    mock_db = mock_db_session
    def _refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    mock_db.refresh = _refresh
    resp = client.post(
        "/api/v1/comms/chat/canned-responses",
        json={"shortcut": "greeting", "title": "Greeting", "content": "Hi there!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["shortcut"] == "/greeting"
    assert body["title"] == "Greeting"


def test_chat_create_conversation_and_send_message_validation(client, mock_db_session):
    mock_db = mock_db_session
    # Customer not found -> 404
    resp = client.post(
        "/api/v1/comms/chat/conversations",
        json={"customer_id": str(uuid.uuid4()), "subject": "Help"},
    )
    assert resp.status_code == 404

    # Conversation exists, empty message -> 400
    conv_id = uuid.uuid4()
    conv = SimpleNamespace(
        id=conv_id,
        tenant_id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
        customer_id=uuid.uuid4(),
        customer=SimpleNamespace(id=uuid.uuid4(), name="Jane"),
        status="OPEN",
        assigned_csr_id=None,
    )

    class _ConvQuery:
        def filter(self, *a, **kw):
            return self

        def options(self, *a, **kw):
            return self

        def first(self):
            return conv

    mock_db.query = lambda model: _ConvQuery()
    resp_empty = client.post(
        f"/api/v1/comms/chat/conversations/{conv_id}/messages",
        json={"message_text": "   "},
    )
    assert resp_empty.status_code == 400


# ---------------------------------------------------------------------------
# Stripe Webhook Route (/api/v1/webhooks/stripe/stripe/webhook)
# ---------------------------------------------------------------------------

def test_stripe_webhook_missing_signature(client):
    resp = client.post("/api/v1/webhooks/stripe/stripe/webhook", content=b"{}")
    assert resp.status_code == 400


def test_stripe_webhook_invalid_signature(client):
    with patch(
        "app.domains.billing.routes_stripe_webhook.StripeService.construct_event",
        side_effect=ValueError("bad signature"),
    ):
        resp = client.post(
            "/api/v1/webhooks/stripe/stripe/webhook",
            content=b"{}",
            headers={"stripe-signature": "t=1,v1=invalid"},
        )
    assert resp.status_code == 400


def test_stripe_webhook_succeeded_and_failed_events(client):
    for event_type in ("payment_intent.succeeded", "payment_intent.payment_failed"):
        with patch(
            "app.domains.billing.routes_stripe_webhook.StripeService.construct_event",
            return_value={"type": event_type, "data": {"object": {"id": "pi_123"}}},
        ):
            resp = client.post(
                "/api/v1/webhooks/stripe/stripe/webhook",
                content=b'{"id":"evt_1"}',
                headers={"stripe-signature": "t=1,v1=valid"},
            )
        assert resp.status_code == 200
        assert resp.json() == {"status": "success"}


# ---------------------------------------------------------------------------
# SSE Events Stream (/api/events/)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sse_events_generator_yields_and_unsubscribes():
    disconnect_calls = 0

    async def _is_disconnected():
        nonlocal disconnect_calls
        disconnect_calls += 1
        return disconnect_calls > 1

    fake_request = SimpleNamespace(
        state=SimpleNamespace(tenant_id="tenant-sse-1"),
        headers={"authorization": "Bearer tok"},
        is_disconnected=_is_disconnected,
    )

    resp = await get_events(fake_request)
    assert resp.media_type == "text/event-stream"

    # Broadcast a message to the subscribed queue
    await event_bus.broadcast("ping", {"ok": True}, tenant_id="tenant-sse-1")

    chunks = []
    async for chunk in resp.body_iterator:
        chunks.append(chunk)
    assert len(chunks) == 1
    assert "ping" in chunks[0]


# ---------------------------------------------------------------------------
# Background Notification Queue Processor (app.main.process_notification_queue)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_process_notification_queue_dispatches_all_channels_and_handles_failure():
    n_sms = SimpleNamespace(
        channel="SMS",
        contact_target="+15551112222",
        message_content="Tech arriving",
        status="pending",
        processed_at=None,
        error_log=None,
    )
    n_voice = SimpleNamespace(
        channel="VOICE",
        contact_target="+15553334444",
        message_content="Reminder call",
        status="pending",
        processed_at=None,
        error_log=None,
    )
    n_email = SimpleNamespace(
        channel="EMAIL",
        contact_target="user@example.com",
        message_content="Invoice ready",
        status="pending",
        processed_at=None,
        error_log=None,
    )

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [n_sms, n_voice, n_email]
    mock_session.execute.return_value = mock_result

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = False

    mock_svc = MagicMock()
    mock_svc.send_email.side_effect = RuntimeError("SMTP down")

    with patch("app.domains.comms.consent_service.channel_allowed", new=AsyncMock(return_value=True)), patch("app.main.AsyncSessionLocal", return_value=mock_cm), patch(
        "app.domains.comms.notification_service.NotificationService",
        return_value=mock_svc,
    ):
        await process_notification_queue()

    assert n_sms.status == "completed"
    assert n_voice.status == "completed"
    assert n_email.status == "failed"
    assert "SMTP down" in n_email.error_log
    mock_svc.send_sms.assert_called_once()
    mock_svc.send_robocall.assert_called_once()
