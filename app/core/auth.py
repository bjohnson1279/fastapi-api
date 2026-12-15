"""Database-backed session validation. Never derive an actor from tenant headers."""
import base64
import hashlib
import hmac
import json
import os
import re
import time
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy import text
from app.core.database import AuthSessionLocal, request_actor
from app.domains.crm.routes_callbacks import callback_actor

STAFF = {'SUPER_ADMIN', 'MANAGER', 'DISPATCHER', 'CUSTOMER_SERVICE_REP', 'DOOR_TO_DOOR_SALES'}
router = APIRouter()

async def authenticate(authorization):
    tenant, identity = callback_actor(authorization)
    claims = json.loads(base64.urlsafe_b64decode(authorization[7:].split('.')[1] + '==='))
    async with AuthSessionLocal() as db:
        row = (await db.execute(text('SELECT id, tenant_id, role, email FROM users WHERE id = CAST(:id AS uuid)'), {'id': identity})).mappings().first()
    if not row or str(row['tenant_id']) != tenant or row['role'] != claims.get('role'):
        raise HTTPException(401, 'Session is no longer valid')
    return dict(id=str(row['id']), tenantId=tenant, role=row['role'], email=row['email'])

class AuthenticationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path.rstrip('/')
        if (
            request.method == 'OPTIONS'
            or path in {'/health', '/api/v1/health', '/api/v1/auth/login'}
            or path.startswith('/api/webhooks/twilio')
            or path == '/api/v1/public/unsubscribe'
            or path.startswith('/api/v1/webhooks/stripe')
        ):
            return await call_next(request)
        try:
            actor = await authenticate(request.headers.get('authorization'))
        except HTTPException as exc:
            return JSONResponse({'error': exc.detail}, status_code=exc.status_code)
        except Exception:
            return JSONResponse({'error': 'Authentication unavailable'}, status_code=503)
        request.state.actor = actor
        request.state.tenant_id = actor['tenantId']
        request.state.user_id = actor['id']
        request.state.user_role = actor['role']
        canonical = re.match(r'^/api/v1/(callbacks|inspections|devices|catalog|recurring|profitability|commercial|jobs|playbooks|safety|visit-calendar)(/|$)', path)
        roles = {'SUPER_ADMIN', 'MANAGER'} if re.match(r'^/api/v1/(hr|finance|inventory|marketing|quotes|invoices|payments|commissions|expenses|accounting)(/|$)', path) else STAFF
        if not canonical and actor['role'] not in roles:
            return JSONResponse({'error': 'Insufficient permissions'}, status_code=403)
        token = request_actor.set(actor)
        try:
            return await call_next(request)
        finally:
            request_actor.reset(token)

@router.get('/me')
async def me(request: Request):
    return JSONResponse({'user': request.state.actor}, headers={'Cache-Control': 'no-store'})

# Password hashing is shared with Node/PHP. Legacy Node scrypt hashes remain readable.
def verify_password(password, stored):
    if re.fullmatch(r'scrypt:[a-f0-9]{32}:[a-f0-9]{128}', stored):
        _, salt, expected = stored.split(':')
        actual = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=64)
    elif re.fullmatch(r'pbkdf2_sha256:600000:[a-f0-9]{32}:[a-f0-9]{64}', stored):
        _, _, salt, expected = stored.split(':')
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600000)
    else:
        return False
    return hmac.compare_digest(actual.hex(), expected)

@router.post('/login')
async def login(request: Request):
    # Distributed limiter; no per-worker bypass and no unbounded in-memory IP map.
    from redis.asyncio import Redis
    secret = os.getenv('JWT_SECRET')
    if not secret:
        raise HTTPException(503, 'Sign-in is not configured')
    redis = Redis.from_url(os.getenv('REDIS_URL', 'redis://redis:6379'))
    try:
        key = 'auth:python:' + (request.client.host if request.client else 'unknown')
        count = await redis.eval("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],900) end; return n", 1, key)
        if count > 10:
            raise HTTPException(429, 'Too many login attempts')
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Sign-in temporarily unavailable') from None
    finally:
        await redis.aclose()
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, 'Invalid JSON') from None
    if not isinstance(body, dict) or not isinstance(body.get('email'), str) or not isinstance(body.get('password'), str) or len(body['email']) > 255 or len(body['password']) > 1024:
        raise HTTPException(400, 'Email and password are required')
    async with AuthSessionLocal() as db:
        row = (await db.execute(text('SELECT id,tenant_id,role,email,password_hash FROM users WHERE email = :email'), {'email': body['email'].strip().lower()})).mappings().first()
        dummy = 'pbkdf2_sha256:600000:' + '0'*32 + ':' + '0'*64
        import asyncio
        valid = await asyncio.to_thread(verify_password, body['password'], row['password_hash'] if row and row['password_hash'].startswith(('scrypt:', 'pbkdf2_sha256:')) else dummy)
        if not row or not valid or row['role'] not in STAFF:
            raise HTTPException(401, 'Invalid email or password')
        if row['password_hash'].startswith('scrypt:'):
            salt = os.urandom(16).hex()
            key = await asyncio.to_thread(hashlib.pbkdf2_hmac, 'sha256', body['password'].encode(), salt.encode(), 600000)
            await db.execute(text('UPDATE users SET password_hash=:hash WHERE id=:id AND password_hash=:old'), {'hash': f'pbkdf2_sha256:600000:{salt}:{key.hex()}', 'id': row['id'], 'old': row['password_hash']})
            await db.commit()
    actor = dict(id=str(row['id']), tenantId=str(row['tenant_id']), role=row['role'], email=row['email'])
    encode = lambda value: base64.urlsafe_b64encode(json.dumps(value, separators=(',', ':')).encode()).rstrip(b'=')
    now = int(time.time())
    data = encode({'alg':'HS256','typ':'JWT'}) + b'.' + encode(dict(actor, iat=now, exp=now+3600))
    token = data + b'.' + base64.urlsafe_b64encode(hmac.new(secret.encode(), data, hashlib.sha256).digest()).rstrip(b'=')
    return JSONResponse({'token': token.decode(), 'user': actor}, headers={'Cache-Control':'no-store'})
