from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from fastapi.testclient import TestClient


def test_property_photos_list_and_upload(client: TestClient, mock_db_session, tmp_path):
    res_list = client.get("/api/v1/properties/prop-1/photos")
    assert res_list.status_code == 200
    assert res_list.json() == []

    with patch("app.domains.crm.routes_properties.UPLOAD_DIR", str(tmp_path)):
        res_up = client.post(
            "/api/v1/properties/prop-1/photos",
            files={"photo": ("perimeter.jpg", b"fake-jpeg-bytes", "image/jpeg")},
            data={"job_id": "job-1", "caption": "North fence", "tags": '{"area":"exterior"}'},
        )
    assert res_up.status_code == 200
    body = res_up.json()
    assert body["property_id"] == "prop-1"
    assert body["caption"] == "North fence"
    assert body["tags"] == {"area": "exterior"}
    assert len(mock_db_session.added) == 1
    assert mock_db_session.committed is True


def test_twilio_inbound_sms_logs_contact_and_broadcasts(client: TestClient, mock_db_session):
    cust_id = uuid4()
    user_id = uuid4()
    tenant_id = uuid4()
    mock_db_session.queue_result([SimpleNamespace(customer_id=cust_id)])
    mock_db_session.queue_result([SimpleNamespace(id=cust_id, user_id=user_id)])
    mock_db_session.queue_result([SimpleNamespace(id=user_id, tenant_id=tenant_id)])

    with patch("app.domains.comms.event_bus.event_bus.broadcast", new_callable=AsyncMock) as mock_bc:
        res = client.post(
            "/api/webhooks/twilio/sms",
            data={"From": "+15551234567", "Body": "Please reschedule"},
        )
    assert res.status_code == 200
    assert "text/xml" in res.headers["content-type"]
    assert "<Response" in res.text
    assert mock_db_session.committed is True
    mock_bc.assert_awaited_once()


def test_twilio_voice_gather_connect_and_invalid(client: TestClient):
    r1 = client.post("/api/webhooks/twilio/voice-gather", data={"Digits": "1"})
    assert r1.status_code == 200
    assert "Connecting you to customer service" in r1.text
    assert "<Dial>" in r1.text

    r2 = client.post("/api/webhooks/twilio/voice-gather", data={"Digits": "9"})
    assert r2.status_code == 200
    assert "Invalid input" in r2.text
