from types import SimpleNamespace
from fastapi.testclient import TestClient


def test_customers_list_and_360_not_found(client: TestClient, mock_db_session):
    cust = SimpleNamespace(
        id="c-1",
        name="Beacon Bistro",
        user=SimpleNamespace(email="owner@beacon.example"),
        properties=[SimpleNamespace(id="p-1")],
        created_at="2026-11-01T00:00:00Z",
    )
    mock_db_session.queue_result([cust])

    res = client.get("/api/v1/customers/")
    assert res.status_code == 200
    assert res.json()[0]["name"] == "Beacon Bistro"
    assert res.json()[0]["propertyCount"] == 1

    mock_db_session.queue_result([])
    missing = client.get("/api/v1/customers/missing-id")
    assert missing.status_code == 404


def test_analytics_labor_costs_and_csv_export(client: TestClient, mock_db_session):
    mock_db_session.queue_result([("tech-1", "alex@example.com", 120, 35, 3)])
    res = client.get("/api/v1/analytics/labor-costs")
    assert res.status_code == 200
    assert res.json() == [
        {
            "technician": "alex@example.com",
            "totalOnSiteMinutes": 120,
            "totalDriveMinutes": 35,
            "jobsCount": 3,
        }
    ]

    mock_db_session.queue_result([])
    csv_res = client.get("/api/v1/analytics/reports/export?format=csv&type=revenue")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "No data available" in csv_res.text

    bad_type = client.get("/api/v1/analytics/reports/export?format=csv&type=unknown")
    assert bad_type.status_code == 200
    assert "Unsupported report type" in bad_type.json()["error"]
