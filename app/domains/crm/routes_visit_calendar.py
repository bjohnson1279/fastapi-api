"""Feature #24: projected recurring visits and visit reminder settings.

Authenticated adapter; policy lives in PostgreSQL visit_calendar_api.
"""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

router = APIRouter()

MAX_BODY = 10_000

STATUS = {
    "P0400": 400,
    "P0401": 401,
    "P0403": 403,
    "P0404": 404,
    "P0409": 409,
    "22P02": 400,
    "22007": 400,
    "22008": 400,
    "22023": 400,
    "23502": 400,
    "23514": 400,
}


def _policy_message(original, code):
    """visit_calendar_api raises P04xx errors with user-facing messages; pass only those through."""
    if not (code or "").startswith("P04"):
        return None
    for candidate in (getattr(original, "__cause__", None), original):
        message = getattr(candidate, "message", None)
        if isinstance(message, str) and message:
            return message
    return None


async def command(request: Request, db: AsyncSession, action: str):
    tenant, actor = callback_actor(request.headers.get("authorization"))
    raw = await request.body() if request.method == "PUT" else b""
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Request too large")
    try:
        body = json.loads(raw) if raw else dict(request.query_params)
        if not isinstance(body, dict):
            raise ValueError()
    except ValueError:
        raise HTTPException(400, "Object required") from None
    try:
        value = (
            await db.execute(
                text("SELECT visit_calendar_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))"),
                dict(action=action, tenant=tenant, actor=actor, body=json.dumps(body)),
            )
        ).scalar_one()
        await db.commit()
        return value
    except Exception as exc:
        await db.rollback()
        original = getattr(exc, "orig", exc)
        code = getattr(original, "sqlstate", None) or getattr(getattr(original, "__cause__", None), "sqlstate", None)
        status = STATUS.get(code, 500)
        if status == 500:
            raise HTTPException(500, "Visit calendar request failed") from None
        raise HTTPException(status, _policy_message(original, code) or "Invalid visit calendar request") from None


def register(method: str, path: str, action: str):
    async def endpoint(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
        response.headers["Cache-Control"] = "no-store"
        return await command(request, db, action)

    router.add_api_route(path, endpoint, methods=[method], name="visit_calendar_" + action + "_" + method + path.replace("/", "_"))


for method, path, action in [
    ("GET", "/projected", "projected"),
    ("GET", "/settings", "settings"),
    ("PUT", "/settings", "save_settings"),
]:
    register(method, path, action)
