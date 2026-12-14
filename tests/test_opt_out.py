"""Feature #19: SMS STOP/START keywords and one-click email unsubscribe."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.domains.comms import consent_service
from app.domains.comms.opt_out import (
    OPT_IN,
    OPT_OUT,
    build_unsubscribe_url,
    classify_sms_keyword,
    list_unsubscribe_headers,
    sign_unsubscribe_token,
    verify_unsubscribe_token,
)
from app.main import process_notification_queue

CUSTOMER = "8f14e45f-ceea-467f-a0e6-3a2f1b2c9d01"
# Produced by the Express API with the same secret: tokens must match across backends.
EXPRESS_TOKEN = "OGYxNGU0NWYtY2VlYS00NjdmLWEwZTYtM2EyZjFiMmM5ZDAx.CReiOXPi9MLDskQ0PbCjyC9sjqgXsuqEHQftdEcCfQg"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_API_URL", "https://api.example.com/")
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("TWILIO_WEBHOOK_BASE_URL", raising=False)


@pytest.mark.parametrize("body", ["STOP", "stop", " Stop. ", "STOPALL", "unsubscribe", "Cancel", "END", "quit", "revoke", "opt out", "Opt-Out", "OPTOUT"])
def test_opt_out_keywords(body):
    assert classify_sms_keyword(body) == OPT_OUT


@pytest.mark.parametrize("body", ["START", "start", "Unstop", "yes"])
def test_opt_in_keywords(body):
    assert classify_sms_keyword(body) == OPT_IN


@pytest.mark.parametrize("body", ["please stop by tomorrow", "Can you cancel my Tuesday visit?", "HELP", "", None, 42])
def test_non_keywords(body):
    assert classify_sms_keyword(body) is None


def test_token_matches_express_and_round_trips():
    assert sign_unsubscribe_token(CUSTOMER) == EXPRESS_TOKEN
    assert verify_unsubscribe_token(EXPRESS_TOKEN) == CUSTOMER


def test_token_rejects_tampering(monkeypatch):
    payload, sig = EXPRESS_TOKEN.split(".")
    other = sign_unsubscribe_token("someone-else").split(".")[0]
    assert verify_unsubscribe_token(f"{other}.{sig}") is None
    assert verify_unsubscribe_token("garbage") is None
    assert verify_unsubscribe_token(f"{EXPRESS_TOKEN}.extra") is None
    assert verify_unsubscribe_token(None) is None
    monkeypatch.setenv("UNSUBSCRIBE_SECRET", "other-secret")
    assert verify_unsubscribe_token(EXPRESS_TOKEN) is None


def test_url_and_headers(monkeypatch):
    url = build_unsubscribe_url(CUSTOMER)
    assert url.startswith("https://api.example.com/api/v1/public/unsubscribe?token=")
    assert list_unsubscribe_headers(CUSTOMER) == {
        "List-Unsubscribe": f"<{url}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    monkeypatch.delenv("UNSUBSCRIBE_SECRET")
    assert build_unsubscribe_url(CUSTOMER) is None
    assert list_unsubscribe_headers(CUSTOMER) is None


def test_stop_disables_sms_for_every_customer_on_the_number(client: TestClient, mock_db_session):
    c1, c2, u1, u2, t1, t2 = (uuid4() for _ in range(6))
    p1 = SimpleNamespace(customer_id=c1, receives_sms=True)
    p2 = SimpleNamespace(customer_id=c2, receives_sms=True)
    prefs2 = SimpleNamespace(sms_enabled=True, opt_out_timestamp=None, updated_at=None)
    mock_db_session.set_results(
        [p1, p2],
        [SimpleNamespace(id=c1, user_id=u1)], [SimpleNamespace(id=u1, tenant_id=t1)], [],
        [SimpleNamespace(id=c2, user_id=u2)], [SimpleNamespace(id=u2, tenant_id=t2)], [prefs2],
    )
    res = client.post("/api/webhooks/twilio/sms", data={"From": "+15551234567", "Body": "STOP"})
    assert res.status_code == 200
    assert "<Response" in res.text
    assert p1.receives_sms is False and p2.receives_sms is False
    assert prefs2.sms_enabled is False and isinstance(prefs2.opt_out_timestamp, datetime)
    created_prefs = [o for o in mock_db_session.added if type(o).__name__ == "NotificationPreference"]
    assert len(created_prefs) == 1 and created_prefs[0].sms_enabled is False
    logs = [o for o in mock_db_session.added if type(o).__name__ == "ContactLog"]
    assert [log.tenant_id for log in logs] == [t1, t2]
    assert all("opt-out" in log.summary for log in logs)
    assert mock_db_session.committed is True


def test_start_reenables_sms(client: TestClient, mock_db_session):
    c1, u1, t1 = uuid4(), uuid4(), uuid4()
    phone = SimpleNamespace(customer_id=c1, receives_sms=False)
    prefs = SimpleNamespace(sms_enabled=False, tcpa_consent_date=None, updated_at=None)
    mock_db_session.set_results([phone], [SimpleNamespace(id=c1, user_id=u1)], [SimpleNamespace(id=u1, tenant_id=t1)], [prefs])
    res = client.post("/api/webhooks/twilio/sms", data={"From": "+15551234567", "Body": "start"})
    assert res.status_code == 200
    assert prefs.sms_enabled is True and isinstance(prefs.tcpa_consent_date, datetime)
    assert phone.receives_sms is True


def test_webhook_rejects_bad_signature_when_token_set(client: TestClient, mock_db_session, monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "real-token")
    monkeypatch.setenv("TWILIO_WEBHOOK_BASE_URL", "https://api.example.com")
    params = {"From": "+15551234567", "Body": "STOP"}
    res = client.post("/api/webhooks/twilio/sms", data=params)
    assert res.status_code == 403
    assert not any("customer_phones" in str(q["statement"]) for q in mock_db_session.executed_queries)

    signature = RequestValidator("real-token").compute_signature("https://api.example.com/api/webhooks/twilio/sms", params)
    res = client.post("/api/webhooks/twilio/sms", data=params, headers={"X-Twilio-Signature": signature})
    assert res.status_code == 200


def test_unsubscribe_get_shows_form_without_unsubscribing(client: TestClient, mock_db_session):
    res = client.get(f"/api/v1/public/unsubscribe?token={EXPRESS_TOKEN}")
    assert res.status_code == 200
    assert '<form method="post"' in res.text
    assert mock_db_session.executed_queries == []


def test_unsubscribe_one_click_post(client: TestClient, mock_db_session):
    user_id, tenant_id = uuid4(), uuid4()
    mock_db_session.set_results([SimpleNamespace(id=CUSTOMER, user_id=user_id)], [SimpleNamespace(id=user_id, tenant_id=tenant_id)], [])
    res = client.post(f"/api/v1/public/unsubscribe?token={EXPRESS_TOKEN}", data={"List-Unsubscribe": "One-Click"})
    assert res.status_code == 200
    assert "You are unsubscribed" in res.text
    prefs = [o for o in mock_db_session.added if type(o).__name__ == "NotificationPreference"]
    assert prefs and prefs[0].email_enabled is False
    assert any(type(o).__name__ == "ContactLog" and o.channel == "EMAIL" for o in mock_db_session.added)


def test_unsubscribe_is_idempotent(client: TestClient, mock_db_session):
    user_id = uuid4()
    mock_db_session.set_results([SimpleNamespace(id=CUSTOMER, user_id=user_id)], [SimpleNamespace(id=user_id, tenant_id=uuid4())], [SimpleNamespace(email_enabled=False)])
    res = client.post(f"/api/v1/public/unsubscribe?token={EXPRESS_TOKEN}")
    assert res.status_code == 200
    assert mock_db_session.added == []


def test_unsubscribe_bad_token_and_unknown_customer(client: TestClient, mock_db_session):
    assert client.post("/api/v1/public/unsubscribe?token=nope").status_code == 400
    assert client.get("/api/v1/public/unsubscribe?token=nope").status_code == 400
    mock_db_session.set_results([])
    assert client.post(f"/api/v1/public/unsubscribe?token={EXPRESS_TOKEN}").status_code == 404


@pytest.mark.asyncio
async def test_channel_allowed_defaults():
    db = AsyncMock()
    empty = MagicMock()
    empty.scalars.return_value.first.return_value = None
    db.execute = AsyncMock(return_value=empty)
    assert await consent_service.channel_allowed(db, uuid4(), "SMS") is True
    assert await consent_service.channel_allowed(db, uuid4(), "EMAIL") is True
    assert await consent_service.channel_allowed(db, uuid4(), "VOICE") is False

    off = MagicMock()
    off.scalars.return_value.first.return_value = SimpleNamespace(sms_enabled=False, email_enabled=False, voice_enabled=None)
    db.execute = AsyncMock(return_value=off)
    assert await consent_service.channel_allowed(db, uuid4(), "SMS") is False
    assert await consent_service.channel_allowed(db, uuid4(), "EMAIL") is False


@pytest.mark.asyncio
async def test_queue_skips_opted_out_channels():
    n_sms = SimpleNamespace(id=uuid4(), customer_id=uuid4(), channel="SMS", contact_target="+1", message_content="Hi", status="pending", processed_at=None, error_log=None)
    queue = MagicMock()
    queue.scalars.return_value.all.return_value = [n_sms]
    db = AsyncMock()
    db.execute = AsyncMock(return_value=queue)
    cm = AsyncMock()
    cm.__aenter__.return_value = db
    svc = MagicMock()
    with patch("app.domains.comms.consent_service.channel_allowed", new=AsyncMock(return_value=False)), \
         patch("app.main.AsyncSessionLocal", return_value=cm), \
         patch("app.domains.comms.notification_service.NotificationService", return_value=svc):
        await process_notification_queue()
    assert n_sms.status == "skipped"
    assert n_sms.error_log == "Opted out"
    svc.send_sms.assert_not_called()


def test_send_email_adds_unsubscribe_headers():
    from app.domains.comms.notification_service import NotificationService

    smtp = MagicMock()
    with patch("app.domains.comms.notification_service.smtplib.SMTP") as smtp_cls:
        smtp_cls.return_value.__enter__.return_value = smtp
        NotificationService().send_email("a@example.com", "Hi", "Body", customer_id=CUSTOMER)
    raw = smtp.sendmail.call_args[0][2]
    assert "List-Unsubscribe: <https://api.example.com/api/v1/public/unsubscribe?token=" in raw
    assert "List-Unsubscribe-Post: List-Unsubscribe=One-Click" in raw
