from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient


def test_safety_routes_dispatch_to_safety_api(client: TestClient, mock_db_session):
    tenant = "11111111-1111-1111-1111-111111111111"
    actor = "22222222-2222-2222-2222-222222222222"
    job_id = "33333333-3333-3333-3333-333333333333"

    mock_db_session.queue_result([{"items": [{"id": "chk-1", "name": "RUP"}]}])
    with patch("app.domains.crm.routes_safety.callback_actor", return_value=(tenant, actor)):
        r1 = client.get("/api/v1/safety/checklists")
    assert r1.status_code == 200
    assert r1.json()["items"][0]["id"] == "chk-1"

    mock_db_session.queue_result([{"id": "log-1", "passed": True, "ppe_verified": True}])
    with patch("app.domains.crm.routes_safety.callback_actor", return_value=(tenant, actor)):
        r2 = client.post(
            f"/api/v1/safety/jobs/{job_id}/verify",
            json={"checklist_id": "chk-1", "ppe_photo_url": "https://img/ppe.jpg", "responses": {"label_read": True}},
        )
    assert r2.status_code == 200
    assert r2.json()["passed"] is True

    mock_db_session.queue_result([{"ready_for_in_progress": True, "passed_logs_count": 1}])
    with patch("app.domains.crm.routes_safety.callback_actor", return_value=(tenant, actor)):
        r3 = client.get(f"/api/v1/safety/jobs/{job_id}/gate")
    assert r3.status_code == 200
    assert r3.json()["ready_for_in_progress"] is True

    mock_db_session.queue_result([{"compliance_rate_pct": 100, "active_checklists": 1}])
    with patch("app.domains.crm.routes_safety.callback_actor", return_value=(tenant, actor)):
        r4 = client.get("/api/v1/safety/compliance-dashboard")
    assert r4.status_code == 200
    assert r4.json()["compliance_rate_pct"] == 100
