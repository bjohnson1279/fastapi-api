from unittest.mock import patch
from fastapi.testclient import TestClient


def test_phase9_fleet_triage_voip_offline_routes(client: TestClient, mock_db_session):
    tenant = "11111111-1111-1111-1111-111111111111"
    actor = "22222222-2222-2222-2222-222222222222"

    mock_db_session.queue_result([{"total_vehicles": 2, "maintenance_alerts": 1}])
    with patch("app.domains.crm.routes_phase9.callback_actor", return_value=(tenant, actor)):
        r1 = client.get("/api/v1/fleet/dashboard")
    assert r1.status_code == 200
    assert r1.json()["total_vehicles"] == 2

    mock_db_session.queue_result([{"detected_intent": "BILLING", "reply": "Check invoices"}])
    with patch("app.domains.crm.routes_phase9.callback_actor", return_value=(tenant, actor)):
        r2 = client.post("/api/v1/triage/message", json={"message": "Question about my invoice"})
    assert r2.status_code == 200
    assert r2.json()["detected_intent"] == "BILLING"

    mock_db_session.queue_result([{"webrtc_enabled": True, "recording_enabled": True}])
    with patch("app.domains.crm.routes_phase9.callback_actor", return_value=(tenant, actor)):
        r3 = client.get("/api/v1/voip/config")
    assert r3.status_code == 200
    assert r3.json()["webrtc_enabled"] is True

    mock_db_session.queue_result([{"applied_count": 2, "deduped_count": 1}])
    with patch("app.domains.crm.routes_phase9.callback_actor", return_value=(tenant, actor)):
        r4 = client.post("/api/v1/offline-sync/events", json={"events": []})
    assert r4.status_code == 200
    assert r4.json()["applied_count"] == 2
