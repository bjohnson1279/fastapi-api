"""Feature #27: OSHA/EPA safety checklists. Policy lives in PostgreSQL safety_api;
these tests cover the FastAPI transport: identity, route ids, body limits and error mapping."""
import asyncio
import base64
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.domains.crm import routes_safety
from app.main import app

TENANT = "11111111-1111-1111-1111-111111111111"
ACTOR = "22222222-2222-2222-2222-222222222222"
SECRET = "unit-test-secret-key"


def bearer():
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    head, body = b64({"alg": "HS256", "typ": "JWT"}), b64({"id": ACTOR, "tenantId": TENANT, "exp": time.time() + 300})
    sig = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return f"Bearer {head}.{body}.{sig}"


def request(method="POST", body=None, query=None, path=None, authorization=True):
    async def read():
        return b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())

    return SimpleNamespace(
        method=method,
        headers={"authorization": bearer()} if authorization else {},
        query_params=query or {},
        path_params=path or {},
        body=read,
    )


def database(result=None, error=None):
    db = AsyncMock()
    if error is not None:
        db.execute.side_effect = error
    else:
        res = MagicMock()
        res.scalar_one.return_value = result
        db.execute.return_value = res
    return db


def pg_error(code, message="sensitive internal detail"):
    err = Exception("wrapped")
    cause = SimpleNamespace(sqlstate=code, message=message)
    err.orig = SimpleNamespace(sqlstate=code, message=message)
    err.orig.__cause__ = cause
    return err


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SECRET)


def test_submit_uses_verified_identity_and_route_job_id():
    db = database({"id": "log-1"})
    req = request(body={"job_id": "forged", "tenant_id": "forged", "responses": {}}, path={"job_id": "job-1"})
    assert asyncio.run(routes_safety.command(req, db, "submit")) == {"id": "log-1"}
    sql, params = db.execute.call_args.args
    assert "safety_api" in str(sql)
    assert params["action"] == "submit" and params["tenant"] == TENANT and params["actor"] == ACTOR
    assert json.loads(params["body"])["job_id"] == "job-1"
    db.commit.assert_awaited_once()


def test_get_reads_query_string():
    db = database([])
    req = request("GET", query={"product_ids": "a,b"}, path={"job_id": "job-1"})
    asyncio.run(routes_safety.command(req, db, "requirements"))
    assert json.loads(db.execute.call_args.args[1]["body"]) == {"product_ids": "a,b", "job_id": "job-1"}


def test_ppe_photo_fits_but_oversized_bodies_do_not():
    db = database({"ok": True})
    photo = {"ppe_photo_data_url": "data:image/png;base64," + "A" * 1_900_000}
    assert asyncio.run(routes_safety.command(request(body=photo), db, "submit")) == {"ok": True}
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(body=b"x" * 2_700_000), database(), "submit"))
    assert exc.value.status_code == 413


def test_non_object_body_is_rejected():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(body=[1]), database(), "submit"))
    assert exc.value.status_code == 400


def test_unauthenticated_never_queries():
    db = database()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(authorization=False), db, "checklists"))
    assert exc.value.status_code == 401 and not db.execute.called


def test_policy_messages_reach_the_technician():
    db = database(error=pg_error("P0409", "Complete the safety checklist before starting this job"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(body={}), db, "submit"))
    assert exc.value.status_code == 409
    assert exc.value.detail == "Complete the safety checklist before starting this job"
    db.rollback.assert_awaited_once()


@pytest.mark.parametrize(
    "code,status",
    [("P0400", 400), ("P0403", 403), ("P0404", 404), ("P0503", 503), ("22P02", 400), ("23514", 400), ("23505", 409), ("XX000", 500)],
)
def test_errors_roll_back_and_hide_internals(code, status):
    db = database(error=pg_error(code))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(body={}), db, "submit"))
    assert exc.value.status_code == status and not db.commit.called
    if not code.startswith("P04"):
        assert "sensitive" not in exc.value.detail


def test_policy_message_falls_back_when_missing():
    err = Exception("x")
    err.orig = SimpleNamespace(sqlstate="P0404")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_safety.command(request(body={}), database(error=err), "log"))
    assert exc.value.status_code == 404 and "denied or invalid" in exc.value.detail


def test_routes_are_mounted():
    paths = {
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        if path.startswith("/api/v1/safety")
        for method in ops
    }
    assert paths == {
        ("GET", "/api/v1/safety/checklists"),
        ("POST", "/api/v1/safety/checklists"),
        ("POST", "/api/v1/safety/checklists/{id}"),
        ("GET", "/api/v1/safety/jobs/{job_id}/requirements"),
        ("POST", "/api/v1/safety/jobs/{job_id}/logs"),
        ("GET", "/api/v1/safety/logs"),
        ("GET", "/api/v1/safety/logs/{id}"),
        ("GET", "/api/v1/safety/summary"),
    }


def test_endpoint_sets_no_store(monkeypatch):
    route = next(r for r in routes_safety.router.routes if r.path == "/summary")
    monkeypatch.setattr(routes_safety, "command", AsyncMock(return_value={"jobs_started": 0}))
    response = SimpleNamespace(headers={})
    assert asyncio.run(route.endpoint(request("GET"), response, db=None)) == {"jobs_started": 0}
    assert response.headers["Cache-Control"] == "no-store"
