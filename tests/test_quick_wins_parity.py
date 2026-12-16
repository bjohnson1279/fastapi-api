from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from app.main import process_notification_queue


def _mock_result(items):
    res = MagicMock()
    res.scalars.return_value.all.return_value = items
    res.scalars.return_value.first.return_value = items[0] if items else None
    return res


def _mock_session_cm(db):
    cm = AsyncMock()
    cm.__aenter__.return_value = db
    cm.__aexit__.return_value = False
    return cm


@pytest.mark.asyncio
async def test_notification_queue_skips_opted_out_channels_and_sends_allowed():
    c1, c2 = uuid4(), uuid4()
    n_sms_blocked = SimpleNamespace(
        id=uuid4(), customer_id=c1, channel="SMS", contact_target="+15550001",
        message_content="Promo", status="pending", processed_at=None, error_log=None,
    )
    n_email_ok = SimpleNamespace(
        id=uuid4(), customer_id=c2, channel="EMAIL", contact_target="ok@example.com",
        message_content="Receipt", status="pending", processed_at=None, error_log=None,
    )

    pref_blocked = SimpleNamespace(sms_enabled=False, email_enabled=True, voice_enabled=False)
    pref_ok = SimpleNamespace(sms_enabled=True, email_enabled=True, voice_enabled=False)

    db = AsyncMock()
    db.execute = AsyncMock(side_effect=[
        _mock_result([n_sms_blocked, n_email_ok]),
        _mock_result([pref_blocked]),  # quiet-hours check for c1
        _mock_result([pref_blocked]),  # channel_allowed check for c1
        _mock_result([pref_ok]),       # quiet-hours check for c2
        _mock_result([pref_ok]),       # channel_allowed check for c2
    ])

    mock_svc = MagicMock()
    with patch("app.main.AsyncSessionLocal", return_value=_mock_session_cm(db)):
        with patch("app.domains.comms.notification_service.NotificationService", return_value=mock_svc):
            await process_notification_queue()

    assert n_sms_blocked.status == "skipped"
    assert n_sms_blocked.error_log == "Opted out"
    mock_svc.send_sms.assert_not_called()

    assert n_email_ok.status == "completed"
    mock_svc.send_email.assert_called_once_with(
        "ok@example.com", "Servicing CRM Update", "Receipt", customer_id=c2
    )


def test_twilio_inbound_stop_updates_existing_preference(client: TestClient, mock_db_session):
    cust_id, user_id, tenant_id = uuid4(), uuid4(), uuid4()
    existing_pref = SimpleNamespace(customer_id=cust_id, sms_enabled=True, opt_out_timestamp=None, updated_at=None)

    mock_db_session.queue_result([SimpleNamespace(customer_id=cust_id)])
    mock_db_session.queue_result([SimpleNamespace(id=cust_id, user_id=user_id)])
    mock_db_session.queue_result([SimpleNamespace(id=user_id, tenant_id=tenant_id)])
    mock_db_session.queue_result([existing_pref])

    with patch("app.domains.comms.event_bus.event_bus.broadcast", new_callable=AsyncMock):
        res = client.post("/api/webhooks/twilio/sms", data={"From": "+15551234567", "Body": " STOP "})

    assert res.status_code == 200
    assert existing_pref.sms_enabled is False
    assert existing_pref.opt_out_timestamp is not None
    assert "<Response" in res.text


def test_twilio_inbound_quit_creates_preference_when_missing(client: TestClient, mock_db_session):
    cust_id, user_id, tenant_id = uuid4(), uuid4(), uuid4()

    mock_db_session.queue_result([SimpleNamespace(customer_id=cust_id)])
    mock_db_session.queue_result([SimpleNamespace(id=cust_id, user_id=user_id)])
    mock_db_session.queue_result([SimpleNamespace(id=user_id, tenant_id=tenant_id)])
    mock_db_session.queue_result([])

    with patch("app.domains.comms.event_bus.event_bus.broadcast", new_callable=AsyncMock):
        res = client.post("/api/webhooks/twilio/sms", data={"From": "+15551234567", "Body": "quit"})

    assert res.status_code == 200
    assert "<Response" in res.text
    # NotificationPreference + ContactLog
    assert len(mock_db_session.added) == 2
    prefs = [obj for obj in mock_db_session.added if hasattr(obj, "sms_enabled")]
    assert len(prefs) == 1 and prefs[0].sms_enabled is False
