from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from fastapi.testclient import TestClient


def test_agreements_download_404_and_sign_error(client: TestClient, mock_db_session):
    ag_id = uuid4()
    mock_db_session.queue_result([])
    r_dl = client.get(f"/api/v1/agreements/{ag_id}/download")
    assert r_dl.status_code == 404

    with patch(
        "app.domains.sales.routes_agreements.SignAgreementUseCase.execute",
        new_callable=AsyncMock,
        side_effect=ValueError("Agreement not found"),
    ):
        r_sign = client.post(f"/api/v1/agreements/{ag_id}/sign", json={"signatureSvg": "<svg/>"})
    assert r_sign.status_code == 400
    assert "Agreement not found" in r_sign.json()["detail"]


def test_territories_list_computes_stats(client: TestClient, mock_db_session):
    now = datetime.now(timezone.utc)
    terr = SimpleNamespace(
        id=uuid4(),
        name="West Metro",
        description="Suburban zone",
        assigned_rep_id=uuid4(),
        assigned_rep=SimpleNamespace(id=uuid4(), email="rep@example.com"),
        color="#3b82f6",
        polygon_coordinates=[[34.0, -118.0], [34.1, -118.0], [34.1, -118.1]],
        quota_target=12000.0,
        is_active=True,
        created_at=now,
        canvass_pins=[
            SimpleNamespace(status=SimpleNamespace(value="PITCHED"), is_do_not_knock=False),
            SimpleNamespace(status=SimpleNamespace(value="SOLD"), is_do_not_knock=False),
            SimpleNamespace(status=SimpleNamespace(value="NOT_HOME"), is_do_not_knock=True),
        ],
        do_not_knock_records=[SimpleNamespace(id=uuid4())],
    )
    mock_db_session.queue_result([terr])

    res = client.get("/api/v1/sales/territories")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["name"] == "West Metro"
    assert data[0]["stats"]["totalPins"] == 3
    assert data[0]["stats"]["sold"] == 1
    assert data[0]["stats"]["conversionRate"] == 100
