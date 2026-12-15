"""Routes added to close REST parity gaps with the shared OpenAPI contract."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

CUSTOMER = "33333333-3333-4333-8333-333333333333"
CAMPAIGN = "44444444-4444-4444-8444-444444444444"


def _log(**overrides):
    base = dict(
        id=uuid4(), job_id=uuid4(), technician_id=uuid4(), inventory_item_id=None,
        chemical_name="Bifenthrin", epa_registration_no="279-3206", quantity_used=1.5, unit="oz",
        target_pests=["ants"], weather_conditions=None, photo_url=None,
        applied_at=datetime(2027, 1, 2, tzinfo=timezone.utc),
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_purchase_orders_alias_serves_the_orders_handlers(client: TestClient, mock_db_session):
    mock_db_session.queue_result([])
    assert client.get("/api/v1/inventory/purchase-orders").status_code == 200
    res = client.post("/api/v1/inventory/purchase-orders", json={"itemId": str(uuid4()), "quantity": 5})
    assert res.status_code == 201
    assert mock_db_session.added[-1].quantity == 5


def test_chemical_logs_list_is_serialized(client: TestClient, mock_db_session):
    log = _log()
    mock_db_session.queue_result([log, _log(applied_at=None, quantity_used=None, inventory_item_id=uuid4())])
    res = client.get(f"/api/v1/inventory/chemical-logs?jobId={log.job_id}&technicianId={log.technician_id}")
    assert res.status_code == 200
    body = res.json()
    assert body[0]["chemicalName"] == "Bifenthrin"
    assert body[0]["jobId"] == str(log.job_id)
    assert body[0]["quantityUsed"] == 1.5
    assert body[0]["appliedAt"].startswith("2027-01-02")
    assert body[1]["appliedAt"] is None and body[1]["inventoryItemId"]


def test_chemical_logs_rejects_bad_filters(client: TestClient):
    assert client.get("/api/v1/inventory/chemical-logs?jobId=nope").status_code == 422


def test_campaign_by_id(client: TestClient, mock_db_session):
    now = datetime.now(timezone.utc)
    camp = SimpleNamespace(id=uuid4(), tenant_id=uuid4(), name="Spring", status="draft", budget=None,
                           start_date=None, end_date=None, created_at=now, updated_at=now)
    mock_db_session.queue_result([camp])
    res = client.get(f"/api/v1/marketing/campaigns/{camp.id}")
    assert res.status_code == 200
    assert res.json()["name"] == "Spring"


def test_campaign_by_id_not_found(client: TestClient):
    assert client.get(f"/api/v1/marketing/campaigns/{uuid4()}").status_code == 404


def test_schedule_followup(client: TestClient, mock_db_session):
    mock_db_session.queue_result([(CUSTOMER,)])
    mock_db_session.queue_result([(CAMPAIGN,)])
    res = client.post("/api/v1/marketing/followups", json={
        "customerId": CUSTOMER, "campaignId": CAMPAIGN, "sequenceType": " winback ", "scheduledDate": "2027-02-01T15:00:00Z",
    })
    assert res.status_code == 201
    body = res.json()
    assert body["sequenceType"] == "winback"
    assert body["campaignId"] == CAMPAIGN
    assert body["sentStatus"] == "pending"
    saved = mock_db_session.added[-1]
    assert str(saved.customer_id) == CUSTOMER
    assert saved.tenant_id == "22222222-2222-4222-8222-222222222222"


def test_schedule_followup_snake_case_without_campaign(client: TestClient, mock_db_session):
    mock_db_session.queue_result([(CUSTOMER,)])
    res = client.post("/api/v1/marketing/followups", json={
        "customer_id": CUSTOMER, "sequence_type": "review", "scheduled_date": "2027-02-01",
    })
    assert res.status_code == 201
    assert res.json()["campaignId"] is None


def test_schedule_followup_validation(client: TestClient):
    good = {"customerId": CUSTOMER, "sequenceType": "x", "scheduledDate": "2027-02-01"}
    for bad in (
        {**good, "customerId": "x"},
        {**good, "campaignId": "x"},
        {**good, "sequenceType": ""},
        {**good, "sequenceType": "x" * 101},
        {**good, "scheduledDate": "later"},
    ):
        assert client.post("/api/v1/marketing/followups", json=bad).status_code == 400, bad


def test_schedule_followup_other_tenant(client: TestClient, mock_db_session):
    body = {"customerId": CUSTOMER, "campaignId": CAMPAIGN, "sequenceType": "x", "scheduledDate": "2027-02-01"}
    assert client.post("/api/v1/marketing/followups", json=body).status_code == 404
    mock_db_session.queue_result([(CUSTOMER,)])
    res = client.post("/api/v1/marketing/followups", json=body)
    assert res.status_code == 404
    assert res.json()["detail"] == "Campaign not found"
    assert mock_db_session.added == []


def test_routing_optimize(client: TestClient):
    result = {"success": True, "sequence": [], "duration": 60, "distance": 100, "geometry": "x"}
    with patch("app.domains.dispatch.routes_routing.RoutingService.optimize_route", AsyncMock(return_value=result)) as optimize:
        res = client.post("/api/v1/routing/optimize", json={"coordinates": [[-111.85, 40.39], [-111.69, 40.23]]})
    assert res.status_code == 200
    assert res.json() == result
    optimize.assert_awaited_once_with([[-111.85, 40.39], [-111.69, 40.23]])


def test_routing_optimize_validation(client: TestClient):
    for coordinates in (None, [], [[0, 0]], [[0, 0], [0]], [[0, 0], ["a", 1]], [[0, 0], [True, 1]], [[0, 0], [200, 1]], [[0, 0]] * 101):
        res = client.post("/api/v1/routing/optimize", json={"coordinates": coordinates})
        assert res.status_code == 400, coordinates


def test_routing_optimize_upstream_failure(client: TestClient):
    with patch("app.domains.dispatch.routes_routing.RoutingService.optimize_route", AsyncMock(side_effect=Exception("OSRM down"))):
        res = client.post("/api/v1/routing/optimize", json={"coordinates": [[0, 0], [1, 1]]})
    assert res.status_code == 502
    assert "OSRM" not in res.text
