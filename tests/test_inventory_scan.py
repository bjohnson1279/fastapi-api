from unittest.mock import patch
from fastapi.testclient import TestClient


def test_inventory_scan_routes_dispatch_to_rpc(client: TestClient, mock_db_session):
    tenant = "11111111-1111-1111-1111-111111111111"
    actor = "22222222-2222-2222-2222-222222222222"
    item_id = "44444444-4444-4444-4444-444444444444"

    mock_db_session.queue_result([{"id": item_id, "barcode": "UPC-123"}])
    with patch("app.domains.crm.routes_inventory_scan.callback_actor", return_value=(tenant, actor)):
        r1 = client.post(f"/api/v1/inventory-scan/items/{item_id}/barcode", json={"barcode": "UPC-123"})
    assert r1.status_code == 200
    assert r1.json()["barcode"] == "UPC-123"

    mock_db_session.queue_result([{"id": item_id, "barcode": "UPC-123", "quantity": 12}])
    with patch("app.domains.crm.routes_inventory_scan.callback_actor", return_value=(tenant, actor)):
        r2 = client.get("/api/v1/inventory-scan/lookup?barcode=UPC-123")
    assert r2.status_code == 200
    assert r2.json()["quantity"] == 12

    mock_db_session.queue_result([{"remaining_quantity": 9, "low_stock_alert": True}])
    with patch("app.domains.crm.routes_inventory_scan.callback_actor", return_value=(tenant, actor)):
        r3 = client.post("/api/v1/inventory-scan/consume", json={"barcode": "UPC-123", "job_id": "33333333-3333-3333-3333-333333333333", "quantity_used": 3, "unit": "oz"})
    assert r3.status_code == 200
    assert r3.json()["low_stock_alert"] is True

    mock_db_session.queue_result([{"items": [{"barcode": "UPC-123", "quantity_used": 3}]}])
    with patch("app.domains.crm.routes_inventory_scan.callback_actor", return_value=(tenant, actor)):
        r4 = client.get("/api/v1/inventory-scan/history")
    assert r4.status_code == 200
    assert r4.json()["items"][0]["barcode"] == "UPC-123"
