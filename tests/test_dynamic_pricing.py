from unittest.mock import patch
from fastapi.testclient import TestClient


def test_pricing_routes_dispatch_to_rpc(client: TestClient, mock_db_session):
    tenant = "11111111-1111-1111-1111-111111111111"
    actor = "22222222-2222-2222-2222-222222222222"

    mock_db_session.queue_result([{"service_type": "TERMITE_BARRIER", "base_price": 200}])
    with patch("app.domains.crm.routes_pricing.callback_actor", return_value=(tenant, actor)):
        r1 = client.post("/api/v1/pricing/rules", json={"service_type": "TERMITE_BARRIER", "base_price": 200})
    assert r1.status_code == 200
    assert r1.json()["base_price"] == 200

    mock_db_session.queue_result([{"base_price": 200, "recommended_price": 260, "estimated_margin_pct": 65.38}])
    with patch("app.domains.crm.routes_pricing.callback_actor", return_value=(tenant, actor)):
        r2 = client.post("/api/v1/pricing/recommend", json={"service_type": "TERMITE_BARRIER", "distance_miles": 20, "pest_risk_score": 80})
    assert r2.status_code == 200
    assert r2.json()["recommended_price"] == 260

    mock_db_session.queue_result([{"total_evaluations": 1, "avg_margin_pct": 65.38}])
    with patch("app.domains.crm.routes_pricing.callback_actor", return_value=(tenant, actor)):
        r3 = client.get("/api/v1/pricing/margin-analytics")
    assert r3.status_code == 200
    assert r3.json()["total_evaluations"] == 1
