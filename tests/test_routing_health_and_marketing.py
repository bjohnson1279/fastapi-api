from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

from app.domains.dispatch.routing_service import RoutingService
from app.domains.crm.health_score_service import HealthScoreService


@pytest.mark.asyncio
async def test_routing_service_optimize_route_success():
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "code": "Ok",
        "waypoints": [
            {"waypoint_index": 1, "name": "Stop 2"},
            {"waypoint_index": 0, "name": "Start 1"},
        ],
        "trips": [{"duration": 420.5, "distance": 3100.0, "geometry": "enc_poly"}],
    }

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = None

    with patch("app.domains.dispatch.routing_service.httpx.AsyncClient", return_value=mock_cm):
        svc = RoutingService()
        result = await svc.optimize_route([[-118.24, 34.05], [-118.3, 34.08]])

    assert result["success"] is True
    assert result["sequence"][0]["name"] == "Start 1"
    assert result["duration"] == 420.5
    assert result["distance"] == 3100.0


@pytest.mark.asyncio
async def test_routing_service_raises_on_non_ok_osrm_code():
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"code": "NoRoute"}

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_client
    mock_cm.__aexit__.return_value = None

    with patch("app.domains.dispatch.routing_service.httpx.AsyncClient", return_value=mock_cm):
        svc = RoutingService()
        with pytest.raises(Exception, match="OSRM routing failed: NoRoute"):
            await svc.optimize_route([[0.0, 0.0], [1.0, 1.0]])


@pytest.mark.asyncio
async def test_health_score_service_creates_and_updates_scores():
    c1 = SimpleNamespace(id=uuid4())
    c2 = SimpleNamespace(id=uuid4())
    existing_score = SimpleNamespace(
        customer_id=c2.id, score=50, risk_level="Medium", factors={}, calculated_at=None
    )

    def _result(items):
        scalars = MagicMock()
        scalars.all.return_value = items
        scalars.first.return_value = items[0] if items else None
        res = MagicMock()
        res.scalars.return_value = scalars
        return res

    def _nps(value):
        res = MagicMock()
        res.scalar_one_or_none.return_value = value
        return res

    db = AsyncMock()
    db.add = MagicMock()
    db.begin_nested = MagicMock(return_value=AsyncMock())
    db.execute = AsyncMock(
        side_effect=[
            _result([c1, c2]),
            # c1: active contract + recent contact + no NPS + no existing score -> 100 Low
            _result([SimpleNamespace(id=uuid4())]),
            _result([SimpleNamespace(chronological_timestamp=datetime.now(timezone.utc) - timedelta(days=5))]),
            _nps(None),
            _result([]),
            # c2: no active contract + stale contact + no NPS + existing score -> 50 Medium
            _result([]),
            _result([SimpleNamespace(chronological_timestamp=datetime.now(timezone.utc) - timedelta(days=90))]),
            _nps(None),
            _result([existing_score]),
        ]
    )

    svc = HealthScoreService()
    await svc.calculate_for_all_customers(db)

    assert db.add.call_count == 1
    created = db.add.call_args[0][0]
    assert created.score == 100
    assert created.risk_level == "Low"
    assert existing_score.score == 50
    assert existing_score.risk_level == "Medium"
    db.commit.assert_awaited_once()


def test_marketing_campaigns_list(client: TestClient, mock_db_session):
    now = datetime.now(timezone.utc)
    camp = SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        name="Spring Barrier Blitz",
        status="active",
        budget=5000.0,
        start_date=now,
        end_date=None,
        created_at=now,
        updated_at=now,
    )
    mock_db_session.queue_result([camp])

    res = client.get("/api/v1/marketing/campaigns")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["name"] == "Spring Barrier Blitz"


def test_chat_conversations_list(client: TestClient, mock_db_session):
    now = datetime.now(timezone.utc)
    conv = SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        customer_id=uuid4(),
        customer=SimpleNamespace(id=uuid4(), name="Alice Customer"),
        assigned_csr_id=None,
        assigned_csr=None,
        status="OPEN",
        subject="Reschedule request",
        last_message_at=now,
        created_at=now,
    )
    mock_db_session.queue_result([conv])
    mock_db_session.queue_result([])  # unread count query
    mock_db_session.queue_result([])  # latest msg query

    res = client.get("/api/v1/comms/chat/conversations")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["subject"] == "Reschedule request"
    assert data[0]["customer"]["name"] == "Alice Customer"
