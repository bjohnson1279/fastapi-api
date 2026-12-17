"""Authenticated Phase 9 adapters (Fleet #31, Triage #30, VoIP #32, Offline Sync #26); policy lives in PostgreSQL."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

ALLOWED_RPCS = {"fleet_api", "triage_api", "voip_api", "offline_sync_api"}


async def _command(request: Request, db: AsyncSession, rpc: str, action: str):
    if rpc not in ALLOWED_RPCS:
        raise HTTPException(400, "Unknown Phase 9 RPC")
    tenant, actor = callback_actor(request.headers.get("authorization"))
    raw = await request.body() if request.method == "POST" else b""
    if len(raw) > 200000:
        raise HTTPException(413, "Request too large")
    try:
        body = json.loads(raw) if raw else dict(request.query_params)
        if not isinstance(body, dict):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Object required") from None
    body.update(request.path_params)
    try:
        value = (
            await db.execute(
                text(
                    f"SELECT {rpc}(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))"
                ),
                dict(action=action, tenant=tenant, actor=actor, body=json.dumps(body)),
            )
        ).scalar_one()
        await db.commit()
        return value
    except Exception as exc:
        await db.rollback()
        original = getattr(exc, "orig", exc)
        code = getattr(original, "sqlstate", None) or getattr(
            getattr(original, "__cause__", None), "sqlstate", None
        )
        status = {
            "P0400": 400, "P0401": 401, "P0403": 403, "P0404": 404, "P0409": 409, "P0503": 503,
            "22P02": 400, "22007": 400, "22008": 400, "22023": 400, "23502": 400, "23514": 400, "23505": 409,
        }.get(code, 500)
        raise HTTPException(status, "Operation failed" if status == 500 else "Request denied or invalid") from None


def _build_router(rpc: str, defs: list[tuple[str, str, str]]) -> APIRouter:
    router = APIRouter()
    for method, path, action in defs:
        def _make_endpoint(r=rpc, a=action):
            async def endpoint(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
                response.headers["Cache-Control"] = "no-store"
                return await _command(request, db, r, a)
            return endpoint
        router.add_api_route(path, _make_endpoint(), methods=[method], name=f"{rpc}_{action}_{method}")
    return router


fleet_router = _build_router("fleet_api", [
    ("GET", "/vehicles", "list_vehicles"),
    ("POST", "/vehicles", "create_vehicle"),
    ("GET", "/maintenance", "list_maintenance"),
    ("POST", "/vehicles/{id}/maintenance", "log_maintenance"),
    ("POST", "/vehicles/{id}/telematics", "ingest_telematics"),
    ("GET", "/dashboard", "dashboard"),
])

triage_router = _build_router("triage_api", [
    ("GET", "/articles", "list_articles"),
    ("POST", "/articles", "upsert_article"),
    ("POST", "/message", "triage"),
    ("POST", "/sessions/{id}/handoff", "handoff_to_csr"),
    ("GET", "/sessions", "list_sessions"),
])

voip_router = _build_router("voip_api", [
    ("GET", "/config", "dialer_config"),
    ("POST", "/calls", "initiate_call"),
    ("POST", "/calls/{id}/complete", "complete_call"),
    ("GET", "/calls", "list_calls"),
])

offline_sync_router = _build_router("offline_sync_api", [
    ("GET", "/map-packs", "list_map_packs"),
    ("POST", "/map-packs", "upsert_map_pack"),
    ("POST", "/route-bundle", "prepare_route_bundle"),
    ("GET", "/route-bundle", "get_route_bundle"),
    ("POST", "/events", "sync_events"),
])
