"""Thin authenticated adapter for the canonical PostgreSQL callback domain."""
import base64
import hashlib
import hmac
import json
import os
import time
import asyncio
import math
import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db, AsyncSessionLocal
from app.models import callbacks as callback_models  # register ORM metadata

router = APIRouter()


def callback_actor(authorization: str | None):
    secret = os.getenv('JWT_SECRET')
    if not secret:
        raise HTTPException(503, 'Callback authentication is not configured')
    try:
        if not authorization or not authorization.startswith('Bearer '):
            raise ValueError()
        head, payload, signature = authorization[7:].split('.')
        if not all(re.fullmatch(r'[A-Za-z0-9_-]+', value) for value in (head,payload,signature)):
            raise ValueError()
        decode = lambda value: base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
        header = json.loads(decode(head))
        if not isinstance(header, dict) or header.get('alg') != 'HS256':
            raise ValueError()
        expected = hmac.new(secret.encode(), f'{head}.{payload}'.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, decode(signature)):
            raise ValueError()
        claims = json.loads(decode(payload))
        if not isinstance(claims, dict) or type(claims.get('exp')) not in (float,int) or not math.isfinite(claims['exp']) or claims['exp'] <= time.time():
            raise ValueError()
        if 'nbf' in claims and (type(claims['nbf']) not in (float,int) or not math.isfinite(claims['nbf']) or claims['nbf'] > time.time()):
            raise ValueError()
        if not isinstance(claims.get('id'), str) or not isinstance(claims.get('tenantId'), str):
            raise ValueError()
        return str(UUID(claims['tenantId'])), str(UUID(claims['id']))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise HTTPException(401, 'Invalid or expired token') from None


async def command(request: Request, db: AsyncSession, action: str):
    tenant, actor = callback_actor(request.headers.get('authorization'))
    raw = await request.body() if request.method == 'POST' else b''
    if len(raw) > 1500000:
        raise HTTPException(413, 'Request too large')
    try:
        body = json.loads(raw) if raw else dict(request.query_params)
        if not isinstance(body, dict):
            raise ValueError()
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, 'Invalid JSON body') from None
    body.update(request.path_params)
    try:
        result = await db.execute(text('SELECT callback_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))'),
                                  dict(action=action, tenant=tenant, actor=actor, body=json.dumps(body)))
        value = result.scalar_one()
        await db.commit()
        return value
    except Exception as exc:
        await db.rollback()
        original = getattr(exc, 'orig', exc)
        code = getattr(original, 'sqlstate', None) or getattr(getattr(original, '__cause__', None), 'sqlstate', None)
        statuses = {'P0400': 400, 'P0401': 401, 'P0403': 403, 'P0404': 404, 'P0409': 409, 'P0503': 503,
                    '22P02': 400, '22007': 400, '22008': 400, '22023': 400, '23502': 400, '23514': 400, '23505': 409}
        status = statuses.get(code, 500)
        message = str(getattr(original, '__cause__', original)).split('\n')[0].split(': ', 1)[-1] if code and code.startswith('P0') else 'Invalid callback fields' if status == 400 else 'Callback operation failed'
        raise HTTPException(status, message) from None


def endpoint(action):
    async def handle(request: Request, db: AsyncSession = Depends(get_db)):
        return await command(request, db, action)
    return handle


@router.get('/events')
async def callback_events(request: Request):
    callback_actor(request.headers.get('authorization'))
    async with AsyncSessionLocal() as db:
        first = await command(request, db, 'list')

    async def stream():
        last = json.dumps(first)
        yield f'event: callbacks\ndata: {last}\n\n'
        while not await request.is_disconnected():
            await asyncio.sleep(15)
            try:
                async with AsyncSessionLocal() as db:
                    value = json.dumps(await command(request, db, 'list'))
                if value != last:
                    last = value
                    yield f'event: callbacks\ndata: {value}\n\n'
                else:
                    yield ': keepalive\n\n'
            except HTTPException:
                break
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control':'no-cache', 'X-Accel-Buffering':'no'})


for method, path, action in [
    ('GET', '/settings', 'settings'), ('POST', '/settings', 'settings'), ('GET', '/options', 'options'),
    ('GET', '/policies', 'policies'), ('POST', '/policies', 'create_policy'), ('POST', '/policies/assign', 'assign_policy'),
    ('GET', '/report', 'report'),
    ('GET', '/', 'list'), ('POST', '/', 'create'), ('GET', '/{id}', 'get'),
    ('GET', '/{id}/attachments/{attachment_id}', 'attachment_get'),
]:
    router.add_api_route(path, endpoint(action), methods=[method], name=f'callback_{action}_{method}')
for path, action in {'assess-coverage': 'assess', 'decision': 'decision', 'visits': 'visit', 'outcome': 'outcome',
                     'quotes': 'quote',
                     'visit-cost': 'visit_cost',
                     'visit-update': 'visit_update',
                     'resolution': 'resolve', 'reopen': 'reopen', 'cancel': 'cancel', 'reply': 'reply',
                     'accept-quote': 'accept_quote', 'attachments': 'attachment'}.items():
    router.add_api_route('/{id}/' + path, endpoint(action), methods=['POST'], name=f'callback_{action}')
