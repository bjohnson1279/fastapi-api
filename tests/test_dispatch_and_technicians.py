from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient


def test_dispatch_endpoints_forward_commands(client: TestClient):
    with patch(
        "app.domains.dispatch.routes_dispatch.job_command",
        new_callable=AsyncMock,
        return_value={"status": "ok", "optimized": True},
    ) as mock_cmd:
        for path, expected_action in [
            ("/api/v1/dispatch/optimize", "optimize"),
            ("/api/v1/dispatch/emergency", "emergency"),
            ("/api/v1/dispatch/auto-schedule", "auto_schedule"),
            ("/api/v1/dispatch/commit-schedule", "commit_schedule"),
        ]:
            res = client.post(path, json={"date": "2026-11-21"})
            assert res.status_code == 200
            assert res.json()["status"] == "ok"
            assert mock_cmd.call_args[0][2] == expected_action


def test_technicians_list_schedule_and_location(client: TestClient):
    with patch(
        "app.domains.dispatch.routes_technicians.job_command",
        new_callable=AsyncMock,
    ) as mock_cmd:
        mock_cmd.return_value = [{"id": "tech-1", "email": "tech@example.com"}]
        r1 = client.get("/api/v1/technicians/")
        assert r1.status_code == 200
        assert r1.json()[0]["id"] == "tech-1"

        mock_cmd.return_value = {
            "items": [
                {
                    "id": "job-1",
                    "status": "scheduled",
                    "scheduled_start": "2026-11-22T09:00:00Z",
                    "scheduled_end": "2026-11-22T10:00:00Z",
                    "customer": {"name": "Alice"},
                    "property": {"address": "123 Main St"},
                },
                {
                    "id": "job-2",
                    "status": "completed",
                    "scheduled_start": "2026-11-21T09:00:00Z",
                    "scheduled_end": "2026-11-21T10:00:00Z",
                    "customer": {"name": "Bob"},
                    "property": {"address": "456 Oak St"},
                },
            ],
            "limit": 25,
            "has_more": False,
            "next_cursor": None,
        }
        r2 = client.get("/api/v1/technicians/tech-1/schedule")
        assert r2.status_code == 200
        body = r2.json()
        assert len(body) == 1
        assert body[0]["customerName"] == "Alice"
        assert body[0]["propertyAddress"] == "123 Main St"

        mock_cmd.return_value = {"id": "tech-1", "lat": 34.05, "lng": -118.24}
        r3 = client.patch("/api/v1/technicians/tech-1/location", json={"lat": 34.05, "lng": -118.24})
        assert r3.status_code == 200
        assert r3.json()["lat"] == 34.05
