from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4
from fastapi.testclient import TestClient


def test_finance_report_and_invoices_routes(client: TestClient, mock_db_session):
    with patch(
        "app.domains.billing.routes.GetFinancialReportUseCase.execute",
        return_value={"mrr": 1200.0, "arr": 14400.0, "totalCommissions": 300.0, "activeContractsCount": 4, "outstandingInvoices": []},
    ):
        r_rep = client.get("/api/v1/finance/report")
    assert r_rep.status_code == 200
    assert r_rep.json()["mrr"] == 1200.0

    inv_id = uuid4()
    mock_db_session.queue_result([{"id": str(inv_id), "total_amount": 150.0, "status": "unpaid"}])
    r_invs = client.get("/api/v1/finance/invoices")
    assert r_invs.status_code == 200
    assert len(r_invs.json()) == 1

    # 404 when invoice not found
    mock_db_session.queue_result([])
    r_404 = client.patch(f"/api/v1/finance/invoices/{inv_id}/status")
    assert r_404.status_code == 404


def test_finance_quotes_list(client: TestClient, mock_db_session):
    now = datetime.now(timezone.utc)
    quote = SimpleNamespace(
        id=uuid4(),
        customer_id=uuid4(),
        property_id=uuid4(),
        total_amount=350.0,
        status="draft",
        created_at=now,
        updated_at=now,
    )
    mock_db_session.queue_result([quote])

    res = client.get("/api/v1/finance/quotes")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["total_amount"] == 350.0
    assert data[0]["status"] == "draft"
