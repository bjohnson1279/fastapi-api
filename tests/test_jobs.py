from fastapi.testclient import TestClient
from app.main import app
from unittest.mock import patch
import os
import hmac
import hashlib
import base64
import json
import time


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _signed_token(secret: str) -> str:
    header = _b64({"alg": "HS256", "typ": "JWT"})
    payload = _b64({
        "id": "11111111-1111-4111-8111-111111111111",
        "tenantId": "22222222-2222-4222-8222-222222222222",
        "role": "MANAGER",
        "exp": int(time.time()) + 600,
    })
    signing_input = f"{header}.{payload}"
    sig = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"Bearer {signing_input}.{sig}"


def test_read_jobs_route_exists(client: TestClient, mock_db_session):
    secret = "fastapi-jobs-route-test-secret"
    mock_db_session.queue_result([{"items": [], "has_more": False, "next_cursor": "", "limit": 50}])
    with patch.dict(os.environ, {"JWT_SECRET": secret}):
        response = client.get("/api/v1/jobs/", headers={"Authorization": _signed_token(secret)})
    assert response.status_code == 200
    assert response.json() == []
