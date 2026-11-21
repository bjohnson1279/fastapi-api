from datetime import date, datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from fastapi.testclient import TestClient
from app.models.all_models import ContractCadence


def test_crm_contracts_list(client: TestClient, mock_db_session):
    contract = SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        customer_id=uuid4(),
        property_id=uuid4(),
        cadence=ContractCadence.MONTHLY,
        start_date=date(2026, 1, 1),
        end_date=None,
        auto_renew=True,
        recurring_amount=299.0,
        status="active",
        created_at=datetime.now(timezone.utc),
        updated_at=None,
    )
    mock_db_session.queue_result([contract])

    res = client.get("/api/v1/contracts/")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["cadence"] == "MONTHLY"


def test_sales_canvass_pins_list(client: TestClient, mock_db_session):
    pin = SimpleNamespace(
        id="pin-1",
        lat=34.05,
        lng=-118.24,
        address="123 Main St",
        status=SimpleNamespace(value="PITCHED"),
        notes="Left brochure",
        sales_rep=SimpleNamespace(email="rep@example.com"),
        created_at="2026-11-15T12:00:00Z",
    )
    mock_db_session.queue_result([pin])

    res = client.get("/api/v1/sales/pins")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["address"] == "123 Main St"
