import base64
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from app.core.auth import authenticate, AuthenticationMiddleware, verify_password
from app.domains.comms.event_bus import EventBus

ACTOR = dict(id='11111111-1111-4111-8111-111111111111', tenantId='22222222-2222-4222-8222-222222222222', role='MANAGER', email='test@example.invalid')
def token(**changes):
    encode = lambda v: base64.urlsafe_b64encode(json.dumps(v).encode()).rstrip(b'=')
    claims = dict(ACTOR, exp=time.time()+3600); claims.update(changes)
    data = encode(dict(alg='HS256')) + b'.' + encode(claims)
    return 'Bearer ' + (data + b'.' + base64.urlsafe_b64encode(hmac.new(b'test-secret',data,hashlib.sha256).digest()).rstrip(b'=')).decode()

@pytest.mark.asyncio
async def test_stored_actor_rejects_changed_role_or_tenant(monkeypatch):
    monkeypatch.setenv('JWT_SECRET','test-secret')
    for role, tenant in [('TECHNICIAN', ACTOR['tenantId']), ('MANAGER','33333333-3333-4333-8333-333333333333')]:
        result=MagicMock(); result.mappings.return_value.first.return_value=dict(id=ACTOR['id'],tenant_id=tenant,role=role,email=ACTOR['email'])
        session=AsyncMock(); session.execute.return_value=result
        factory=MagicMock(); factory.return_value.__aenter__=AsyncMock(return_value=session)
        with patch('app.core.auth.AsyncSessionLocal',factory):
            with pytest.raises(Exception) as error: await authenticate(token())
            assert error.value.status_code == 401

def test_missing_and_expired_sessions_never_reach_handlers(monkeypatch):
    monkeypatch.setenv('JWT_SECRET','test-secret')
    app=FastAPI(); app.add_middleware(AuthenticationMiddleware)
    @app.get('/api/v1/customers')
    def protected(): raise AssertionError('handler must not execute')
    client=TestClient(app)
    for headers in [{}, {'Authorization': token(exp=0)}, {'X-Tenant-Id': ACTOR['tenantId']}]:
        assert client.get('/api/v1/customers',headers=headers).status_code == 401

def test_technician_cannot_read_staff_endpoints():
    app=FastAPI(); app.add_middleware(AuthenticationMiddleware)
    @app.get('/api/v1/hr/staff')
    def protected(): raise AssertionError('handler must not execute')
    with patch('app.core.auth.authenticate',AsyncMock(return_value=dict(ACTOR,role='TECHNICIAN'))):
        assert TestClient(app).get('/api/v1/hr/staff').status_code == 403

@pytest.mark.asyncio
async def test_event_delivery_is_partitioned_and_unattributed_events_are_dropped():
    bus=EventBus(); a=bus.subscribe('a'); b=bus.subscribe('b')
    await bus.broadcast('test',{'tenant_id':'b'},'a')
    await bus.broadcast('unattributed',{})
    assert a.qsize()==1 and b.empty()
    bus.unsubscribe(a);bus.unsubscribe(b)

def test_portable_password_hash_matches_node_and_php():
    salt='0'*32
    key=hashlib.pbkdf2_hmac('sha256',b'correct',salt.encode(),600000).hex()
    stored=f'pbkdf2_sha256:600000:{salt}:{key}'
    assert verify_password('correct',stored)
    assert not verify_password('wrong',stored)
    assert not verify_password('hashed_pass','hashed_pass')
