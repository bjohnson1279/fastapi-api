"""Feature #24: projected recurring visits and visit reminder settings. Policy lives in
PostgreSQL visit_calendar_api; these tests cover the FastAPI transport and error mapping."""
import asyncio
import base64
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.domains.crm import routes_visit_calendar as routes
from app.domains.comms import pre_visit_cron
from app.main import app

TENANT = "11111111-1111-1111-1111-111111111111"
ACTOR = "22222222-2222-2222-2222-222222222222"
SECRET = "unit-test-secret-key"


def bearer():
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    head, body = b64({"alg": "HS256", "typ": "JWT"}), b64({"id": ACTOR, "tenantId": TENANT, "exp": time.time() + 300})
    sig = base64.urlsafe_b64encode(hmac.new(SECRET.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return f"Bearer {head}.{body}.{sig}"


def request(method="PUT", body=None, query=None, path=None, authorization=True):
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


def test_save_settings_uses_verified_identity():
    db = database({"reminder_48h": False})
    req = request(body={"reminder_48h": False})
    assert asyncio.run(routes.command(req, db, "save_settings")) == {"reminder_48h": False}
    sql, params = db.execute.call_args.args
    assert "visit_calendar_api" in str(sql)
    assert params["action"] == "save_settings" and params["tenant"] == TENANT and params["actor"] == ACTOR
    assert json.loads(params["body"]) == {"reminder_48h": False}
    db.commit.assert_awaited_once()


def test_get_reads_query_string():
    db = database([])
    req = request("GET", query={"from": "2026-12-01", "through": "2027-01-01"})
    assert asyncio.run(routes.command(req, db, "projected")) == []
    assert json.loads(db.execute.call_args.args[1]["body"]) == {"from": "2026-12-01", "through": "2027-01-01"}


def test_oversized_and_non_object_bodies_are_rejected():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request(body=b"x" * 10_001), database(), "save_settings"))
    assert exc.value.status_code == 413
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request(body=[1]), database(), "save_settings"))
    assert exc.value.status_code == 400


def test_unauthenticated_never_queries():
    db = database()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request("GET", authorization=False), db, "settings"))
    assert exc.value.status_code == 401 and not db.execute.called


def test_policy_messages_pass_through():
    db = database(error=pg_error("P0403", "Only managers can change visit reminders"))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request(body={}), db, "save_settings"))
    assert exc.value.status_code == 403 and exc.value.detail == "Only managers can change visit reminders"
    db.rollback.assert_awaited_once()


@pytest.mark.parametrize("code,status", [("P0400", 400), ("P0401", 401), ("P0404", 404), ("P0409", 409), ("22P02", 400), ("22008", 400), ("XX000", 500)])
def test_errors_roll_back_and_hide_internals(code, status):
    db = database(error=pg_error(code))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request("GET"), db, "projected"))
    assert exc.value.status_code == status and not db.commit.called
    if not code.startswith("P04"):
        assert "sensitive" not in exc.value.detail


def test_policy_message_falls_back_when_missing():
    err = Exception("x")
    err.orig = SimpleNamespace(sqlstate="P0400")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes.command(request("GET"), database(error=err), "projected"))
    assert exc.value.status_code == 400 and exc.value.detail == "Invalid visit calendar request"


def test_routes_are_mounted():
    paths = {
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        if path.startswith("/api/v1/visit-calendar")
        for method in ops
    }
    assert paths == {
        ("GET", "/api/v1/visit-calendar/projected"),
        ("GET", "/api/v1/visit-calendar/settings"),
        ("PUT", "/api/v1/visit-calendar/settings"),
    }


def test_endpoint_sets_no_store(monkeypatch):
    route = next(r for r in routes.router.routes if r.path == "/settings" and "GET" in r.methods)
    monkeypatch.setattr(routes, "command", AsyncMock(return_value={"reminder_48h": True}))
    response = SimpleNamespace(headers={})
    assert asyncio.run(route.endpoint(request("GET"), response, db=None)) == {"reminder_48h": True}
    assert response.headers["Cache-Control"] == "no-store"


def test_reminder_cron_runs_the_shared_sweep():
    session = AsyncMock()
    res = MagicMock()
    res.scalar_one.return_value = {"reminder_48h": 1, "reminder_same_day": 0, "completed_notice": 0}
    session.execute.return_value = res

    @asynccontextmanager
    async def factory():
        yield session

    with patch.object(pre_visit_cron, "AsyncSessionLocal", factory):
        assert asyncio.run(pre_visit_cron.generate_pre_visit_notifications())["reminder_48h"] == 1
    assert "queue_visit_reminders()" in str(session.execute.call_args.args[0])
    session.commit.assert_awaited_once()


def test_reminder_cron_survives_errors():
    @asynccontextmanager
    async def failing():
        s = AsyncMock()
        s.execute.side_effect = RuntimeError("db fail")
        yield s

    with patch.object(pre_visit_cron, "AsyncSessionLocal", failing):
        assert asyncio.run(pre_visit_cron.generate_pre_visit_notifications()) is None


def test_reminder_cron_is_scheduled_every_15_minutes():
    import inspect
    from app import main

    assert "generate_pre_visit_notifications), 'cron', minute='*/15'" in inspect.getsource(main.lifespan)
