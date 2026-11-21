from types import SimpleNamespace
from fastapi.testclient import TestClient


def test_hr_get_staff_and_courses(client: TestClient, mock_db_session):
    staff_user = SimpleNamespace(
        id="u-1",
        email="tech@example.com",
        role=SimpleNamespace(value="TECHNICIAN"),
        certifications=[
            SimpleNamespace(
                id="cert-1",
                course=SimpleNamespace(title="EPA Safety"),
                status="active",
                expires_at="2027-01-01",
            )
        ],
        commissions=[
            SimpleNamespace(amount=150.0, is_clawed_back=False),
            SimpleNamespace(amount=50.0, is_clawed_back=True),
        ],
    )
    mock_db_session.queue_result([staff_user])

    res = client.get("/api/v1/hr/staff")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 1
    assert body[0]["email"] == "tech@example.com"
    assert body[0]["totalCommissions"] == 150.0
    assert body[0]["certifications"][0]["course"] == "EPA Safety"

    course = SimpleNamespace(
        id="course-1",
        title="EPA Safety",
        description="Annual compliance",
        is_mandatory=True,
        validity_months=12,
    )
    mock_db_session.queue_result([course])
    res_courses = client.get("/api/v1/hr/courses")
    assert res_courses.status_code == 200
    assert res_courses.json()[0]["title"] == "EPA Safety"


def test_hr_download_document_rejects_invalid_uuid(client: TestClient):
    res = client.get("/api/v1/hr/documents/not-a-uuid/download")
    assert res.status_code == 404


def test_inventory_record_chemical_application_validates_required_fields(client: TestClient):
    res = client.post("/api/v1/inventory/chemical-logs", json={"chemicalName": "Bifenthrin"})
    assert res.status_code == 400
    assert "Missing required" in res.json()["detail"]
