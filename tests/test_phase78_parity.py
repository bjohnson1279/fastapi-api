from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from app.main import is_within_quiet_hours
from app.core.audit_middleware import _sanitize_payload
from app.domains.crm.health_score_service import HealthScoreService


def test_quiet_hours_helper_overnight_and_same_day():
    assert is_within_quiet_hours("22:00", "07:00", datetime(2026, 12, 15, 23, 30)) is True
    assert is_within_quiet_hours("22:00", "07:00", datetime(2026, 12, 15, 6, 15)) is True
    assert is_within_quiet_hours("22:00", "07:00", datetime(2026, 12, 15, 14, 0)) is False
    assert is_within_quiet_hours("09:00", "12:00", datetime(2026, 12, 15, 10, 0)) is True
    assert is_within_quiet_hours(None, None, datetime(2026, 12, 15, 10, 0)) is False


def test_audit_middleware_sanitizes_sensitive_keys():
    cleaned = _sanitize_payload({"name": "Acme", "password": "secret", "nested": {"token": "abc", "ok": 1}})
    assert cleaned == {"name": "Acme", "password": "***", "nested": {"token": "***", "ok": 1}}


@pytest.mark.asyncio
async def test_health_score_service_applies_nps_detractor_score():
    cust = SimpleNamespace(id=uuid4())
    existing = SimpleNamespace(customer_id=cust.id, score=50, risk_level="Medium", factors={}, calculated_at=None)

    def _res(items=None, scalar_val=None):
        r = MagicMock()
        r.scalars.return_value.all.return_value = items or []
        r.scalars.return_value.first.return_value = items[0] if items else None
        r.scalar.return_value = scalar_val
        return r

    db = AsyncMock()
    db.execute = AsyncMock(side_effect=[
        _res([cust]),                                      # customers
        _res([SimpleNamespace(status="active")]),          # active contracts (+30)
        _res([]),                                          # recent contacts
        _res([existing]),                                  # existing score
    ])

    nps_payload = {"score": 3, "category": "detractor", "adjustment": -20}
    with patch("app.domains.crm.health_score_service.customer_nps_signal", new_callable=AsyncMock, return_value=nps_payload):
        await HealthScoreService().calculate_for_all_customers(db)
    assert existing.score == 60  # 50 + 30 - 20
    assert existing.factors["nps"] == nps_payload


def test_booking_reschedule_and_cancel_endpoints(client: TestClient, mock_db_session, monkeypatch):
    monkeypatch.setenv("BOOKING_BLACKOUT_DATES", "2026-12-25")
    monkeypatch.setenv("BOOKING_MIN_NOTICE_HOURS", "24")

    # Blackout rejected
    r_blackout = client.post("/api/v1/booking/job-1/reschedule", json={"date": "2026-12-25", "time": "10:00"})
    assert r_blackout.status_code == 400

    # Valid reschedule (> 24h notice)
    far_future = datetime.utcnow() + timedelta(hours=72)
    mock_db_session.queue_result([("job-1", "scheduled", far_future)])
    r_ok = client.post("/api/v1/booking/job-1/reschedule", json={"date": "2026-12-29", "time": "10:00"})
    assert r_ok.status_code == 200
    assert r_ok.json()["rescheduled"] is True

    # Valid cancel (> 24h notice)
    mock_db_session.queue_result([("job-1", "scheduled", far_future)])
    r_cancel = client.post("/api/v1/booking/job-1/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["cancelled"] is True


def test_analytics_export_churn_and_territory_csv(client: TestClient, mock_db_session):
    mock_db_session.queue_result([
        SimpleNamespace(customer_id="c1", score=40, risk_level="High", calculated_at="2026-12-15")
    ])
    r_churn = client.get("/api/v1/analytics/reports/export?type=churn&format=csv")
    assert r_churn.status_code == 200
    assert "c1" in r_churn.text

    mock_db_session.queue_result([
        SimpleNamespace(name="South Zone", is_active=True, quota_target=60000)
    ])
    r_terr = client.get("/api/v1/analytics/reports/export?type=territory&format=csv")
    assert r_terr.status_code == 200
    assert "South Zone" in r_terr.text
