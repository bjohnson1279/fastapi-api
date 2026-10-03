from fastapi.testclient import TestClient
import pytest


def test_list_surveys_success(client: TestClient, mock_db_session):
    """Test GET /api/v1/surveys/ returns a list of surveys."""
    mock_surveys = [
        {
            "id": "srv-101",
            "customer_id": "cust-201",
            "job_id": "job-301",
            "technician_id": "tech-401",
            "status": "sent",
            "sent_at": "2026-10-01T09:00:00",
            "expires_at": "2026-10-08T09:00:00",
            "nps_score": 10,
            "comments": "Fantastic experience!",
            "responded_at": "2026-10-02T11:00:00",
            "customer_name": "Jane Doe",
        },
        {
            "id": "srv-102",
            "customer_id": "cust-202",
            "job_id": "job-302",
            "technician_id": "tech-402",
            "status": "completed",
            "sent_at": "2026-09-25T14:00:00",
            "expires_at": "2026-10-02T14:00:00",
            "nps_score": 8,
            "comments": "Good overall.",
            "responded_at": "2026-09-26T10:00:00",
            "customer_name": "Bob Smith",
        },
    ]
    mock_db_session.queue_result(mock_surveys)

    response = client.get("/api/v1/surveys/")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["id"] == "srv-101"
    assert data[0]["customer_name"] == "Jane Doe"
    assert data[0]["nps_score"] == 10
    assert data[1]["id"] == "srv-102"
    assert data[1]["comments"] == "Good overall."


def test_list_surveys_empty(client: TestClient, mock_db_session):
    """Test GET /api/v1/surveys/ returns an empty list when no surveys exist."""
    mock_db_session.queue_result([])

    response = client.get("/api/v1/surveys/")
    assert response.status_code == 200
    data = response.json()
    assert data == []


def test_nps_dashboard_calculation(client: TestClient, mock_db_session):
    """
    Test GET /api/v1/surveys/nps-dashboard calculates metrics correctly.
    Scores: [10, 9, 8, 7, 6, 2]
    - Total: 6
    - Promoters (>=9): 2 (10, 9)
    - Passives (7-8): 2 (8, 7)
    - Detractors (<=6): 2 (6, 2)
    - NPS: round(((2 - 2) / 6) * 100) = 0
    - Avg: round((10 + 9 + 8 + 7 + 6 + 2) / 6, 1) = round(42 / 6, 1) = 7.0
    """
    mock_db_session.queue_result([(10,), (9,), (8,), (7,), (6,), (2,)])

    response = client.get("/api/v1/surveys/nps-dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 6
    assert data["promoters"] == 2
    assert data["passives"] == 2
    assert data["detractors"] == 2
    assert data["npsScore"] == 0
    assert data["avgScore"] == 7.0


def test_nps_dashboard_high_promoters(client: TestClient, mock_db_session):
    """
    Test GET /api/v1/surveys/nps-dashboard with high NPS scores.
    Scores: [10, 10, 9, 8]
    - Total: 4
    - Promoters: 3
    - Passives: 1
    - Detractors: 0
    - NPS: round(((3 - 0) / 4) * 100) = 75
    - Avg: round((10 + 10 + 9 + 8) / 4, 1) = 9.2
    """
    mock_db_session.queue_result([(10,), (10,), (9,), (8,)])

    response = client.get("/api/v1/surveys/nps-dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 4
    assert data["promoters"] == 3
    assert data["passives"] == 1
    assert data["detractors"] == 0
    assert data["npsScore"] == 75
    assert data["avgScore"] == 9.2


def test_nps_dashboard_empty(client: TestClient, mock_db_session):
    """Test GET /api/v1/surveys/nps-dashboard handles no scores gracefully."""
    mock_db_session.queue_result([])

    response = client.get("/api/v1/surveys/nps-dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 0
    assert data["promoters"] == 0
    assert data["passives"] == 0
    assert data["detractors"] == 0
    assert data["npsScore"] == 0
    assert data["avgScore"] == 0.0


def test_get_survey_by_id_found(client: TestClient, mock_db_session):
    """Test GET /api/v1/surveys/{survey_id} returns survey details when found."""
    mock_survey = {
        "id": "survey-abc-123",
        "tenant_id": "ten-1",
        "customer_id": "cust-1",
        "job_id": "job-1",
        "technician_id": "tech-1",
        "status": "completed",
        "sent_at": "2026-10-01T08:00:00",
        "expires_at": "2026-10-08T08:00:00",
        "nps_score": 9,
        "comments": "Very professional and punctual.",
        "responded_at": "2026-10-01T12:00:00",
    }
    mock_db_session.queue_result([mock_survey])

    response = client.get("/api/v1/surveys/survey-abc-123")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "survey-abc-123"
    assert data["nps_score"] == 9
    assert data["comments"] == "Very professional and punctual."


def test_get_survey_by_id_not_found(client: TestClient, mock_db_session):
    """Test GET /api/v1/surveys/{survey_id} handles non-existent survey."""
    mock_db_session.queue_result([])

    response = client.get("/api/v1/surveys/nonexistent-id")
    # Endpoint returns ({"error": "Survey not found"}, 404)
    content = response.json()
    assert "Survey not found" in str(content)


def test_create_survey(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/ successfully creates a survey record."""
    payload = {
        "tenantId": "00000000-0000-0000-0000-000000000001",
        "customerId": "00000000-0000-0000-0000-000000000002",
        "jobId": "00000000-0000-0000-0000-000000000003",
        "technicianId": "00000000-0000-0000-0000-000000000004",
    }
    response = client.post("/api/v1/surveys/", json=payload)
    assert response.status_code == 200
    assert response.json() == {"status": "created"}
    assert mock_db_session.committed is True
    assert len(mock_db_session.executed_queries) >= 1


def test_submit_response_valid(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/{survey_id}/respond successfully submits an NPS response."""
    payload = {
        "npsScore": 10,
        "comments": "Outstanding customer service!",
    }
    response = client.post("/api/v1/surveys/srv-123/respond", json=payload)
    assert response.status_code == 200
    assert response.json() == {"status": "submitted"}
    assert mock_db_session.committed is True


def test_submit_response_boundary_scores(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/{survey_id}/respond with boundary scores 0 and 10."""
    response_0 = client.post("/api/v1/surveys/srv-123/respond", json={"npsScore": 0, "comments": "Terrible"})
    assert response_0.status_code == 200
    assert response_0.json() == {"status": "submitted"}

    response_10 = client.post("/api/v1/surveys/srv-123/respond", json={"npsScore": 10, "comments": "Perfect"})
    assert response_10.status_code == 200
    assert response_10.json() == {"status": "submitted"}


def test_submit_response_invalid_score_negative(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/{survey_id}/respond rejects negative NPS score."""
    response = client.post("/api/v1/surveys/srv-123/respond", json={"npsScore": -1})
    content = response.json()
    assert "NPS score must be between 0 and 10" in str(content)


def test_submit_response_invalid_score_exceeds_max(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/{survey_id}/respond rejects score > 10."""
    response = client.post("/api/v1/surveys/srv-123/respond", json={"npsScore": 11})
    content = response.json()
    assert "NPS score must be between 0 and 10" in str(content)


def test_submit_response_missing_nps_score(client: TestClient, mock_db_session):
    """Test POST /api/v1/surveys/{survey_id}/respond rejects submission without npsScore."""
    response = client.post("/api/v1/surveys/srv-123/respond", json={"comments": "Forgot the score"})
    content = response.json()
    assert "NPS score must be between 0 and 10" in str(content)
