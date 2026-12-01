from fastapi.testclient import TestClient
import pytest
from datetime import datetime


def test_get_available_slots_success(client: TestClient):
    """Test GET /api/v1/booking/slots returns 2-hour slots for the given date."""
    response = client.get("/api/v1/booking/slots", params={"date": "2026-10-04"})
    assert response.status_code == 200
    slots = response.json()
    assert isinstance(slots, list)
    assert len(slots) == 4
    expected_times = ["08:00", "10:00", "12:00", "14:00"]
    assert [s["time"] for s in slots] == expected_times
    for slot in slots:
        assert slot["available"] is True


def test_get_available_slots_missing_date(client: TestClient):
    """Test GET /api/v1/booking/slots requires date query parameter."""
    response = client.get("/api/v1/booking/slots")
    assert response.status_code == 422


def test_create_booking_success(client: TestClient, mock_db_session):
    """Test POST /api/v1/booking/ schedules a new job booking."""
    payload = {
        "tenantId": "00000000-0000-0000-0000-000000000001",
        "customerId": "00000000-0000-0000-0000-000000000002",
        "propertyId": "00000000-0000-0000-0000-000000000003",
        "date": "2026-10-15",
        "time": "10:00",
        "notes": "Backyard gate access code is 5678",
    }
    response = client.post("/api/v1/booking/", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "booked"
    assert body["jobStatus"] == "draft"
    assert body["autoApproved"] is False
    assert mock_db_session.committed is True

    # Verify query parameters passed to the database execution
    assert len(mock_db_session.executed_queries) >= 1
    booking_query = None
    for q in mock_db_session.executed_queries:
        if "INSERT INTO jobs" in str(q["statement"]):
            booking_query = q
            break

    assert booking_query is not None
    params = booking_query["params"]
    assert params["tenant_id"] == payload["tenantId"]
    assert params["customer_id"] == payload["customerId"]
    assert params["property_id"] == payload["propertyId"]
    assert params["status"] == "draft"
    assert params["start"] == datetime(2026, 10, 15, 10, 0)
    assert params["end"] == datetime(2026, 10, 15, 12, 0)


def test_create_booking_different_slot(client: TestClient, mock_db_session):
    """Test POST /api/v1/booking/ with an afternoon slot."""
    payload = {
        "tenantId": "tenant-xyz",
        "customerId": "customer-abc",
        "propertyId": "property-123",
        "date": "2026-11-01",
        "time": "14:00",
        "notes": "Afternoon appointment",
    }
    response = client.post("/api/v1/booking/", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "booked"
    assert mock_db_session.committed is True


def test_create_booking_invalid_date_format(client: TestClient, mock_db_session):
    """Test POST /api/v1/booking/ with invalid date string raises an error."""
    payload = {
        "tenantId": "tenant-xyz",
        "customerId": "customer-abc",
        "propertyId": "property-123",
        "date": "invalid-date",
        "time": "10:00",
    }
    # strptime fails with ValueError, yielding 500 in FastAPI
    try:
        response = client.post("/api/v1/booking/", json=payload)
        assert response.status_code in [400, 422, 500]
    except ValueError:
        # TestClient may propagate uncaught ValueError in some starlette versions
        pass


def test_create_booking_missing_field(client: TestClient, mock_db_session):
    """Test POST /api/v1/booking/ with missing required field raises an error."""
    payload = {
        "tenantId": "tenant-xyz",
        "customerId": "customer-abc",
        # Missing "date"
        "time": "10:00",
    }
    try:
        response = client.post("/api/v1/booking/", json=payload)
        assert response.status_code in [400, 422, 500]
    except KeyError:
        # TestClient may propagate uncaught KeyError
        pass
