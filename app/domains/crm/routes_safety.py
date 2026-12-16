"""Feature #27: OSHA/EPA safety checklists. Authenticated adapter; policy lives in PostgreSQL safety_api."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

router = APIRouter()

# PPE photos are data URLs of up to 2 MB.
MAX_BODY = 2_600_000

STATUS = {
    "P0400": 400,
    "P0401": 401,
    "P0403": 403,
    "P0404": 404,
    "P0409": 409,
    "P0503": 503,
    "22P02": 400,
    "22007": 400,
    "22008": 400,
    "22023": 400,
    "23502": 400,
    "23514": 400,
    "23505": 409,
}


def _policy_message(original, code):
    """safety_api raises P04xx errors with messages written for the technician; pass only those through."""
    if not (code or "").startswith("P04"):
        return None
    for candidate in (getattr(original, "__cause__", None), original):
        message = getattr(candidate, "message", None)
        if isinstance(message, str) and message:
            return message
    return None


async def command(request: Request, db: AsyncSession, action: str):
    tenant, actor = callback_actor(request.headers.get("authorization"))
    raw = await request.body() if request.method == "POST" else b""
    if len(raw) > MAX_BODY:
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
                text("SELECT safety_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))"),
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
            raise HTTPException(500, "Safety operation failed") from None
        raise HTTPException(status, _policy_message(original, code) or "Safety request denied or invalid; reload if it changed") from None


def register(method: str, path: str, action: str):
    async def endpoint(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
        response.headers["Cache-Control"] = "no-store"
        return await command(request, db, action)

    router.add_api_route(path, endpoint, methods=[method], name="safety_" + action + "_" + method + path.replace("/", "_"))


for method, path, action in [
    ("GET", "/checklists", "checklists"),
    ("POST", "/checklists", "save_checklist"),
    ("POST", "/checklists/{id}", "save_checklist"),
    ("GET", "/jobs/{job_id}/requirements", "requirements"),
    ("POST", "/jobs/{job_id}/logs", "submit"),
    ("GET", "/logs", "logs"),
    ("GET", "/logs/{id}", "log"),
    ("GET", "/summary", "summary"),
]:
    register(method, path, action)
