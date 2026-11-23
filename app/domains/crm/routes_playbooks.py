"""Authenticated property service playbook adapter; policy lives in PostgreSQL."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

router = APIRouter()


async def command(request: Request, db: AsyncSession, action: str):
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
                    "SELECT playbook_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))"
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
        }.get(code, 500)
        raise HTTPException(
            status,
            "Playbook operation failed"
            if status == 500
            else "Playbook request denied or invalid; reload if it changed",
        ) from None


def register(method: str, path: str, action: str):
    async def endpoint(
        request: Request, response: Response, db: AsyncSession = Depends(get_db)
    ):
        response.headers["Cache-Control"] = "no-store"
        return await command(request, db, action)

    router.add_api_route(path, endpoint, methods=[method], name="playbook_" + action + "_" + method)


for method, path, action in [
    ("GET", "/settings", "settings"),
    ("POST", "/settings", "settings"),
    ("GET", "/options", "options"),
    ("GET", "/completion-check", "completion_check"),
    ("POST", "/briefs", "save_brief"),
    ("POST", "/templates", "publish_template"),
    ("POST", "/templates/retire", "retire_template"),
    ("POST", "/assignments", "assign_template"),
    ("GET", "/", "list"),
    ("POST", "/", "start_run"),
    ("GET", "/{id}", "get"),
]:
    register(method, path, action)

for action in ["acknowledge", "save_run", "submit", "review"]:
    register("POST", "/{id}/" + action, action)
