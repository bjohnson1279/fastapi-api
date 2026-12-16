import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.core import database as db_mod
from app import main as main_mod


class DummyConn:
    def __init__(self, dialect_name='postgresql'):
        self.dialect = SimpleNamespace(name=dialect_name)
        self.executed = []

    def execute(self, stmt, params=None):
        self.executed.append((str(stmt), params))


def test_url_and_set_verified_context_and_current_tenant_id(monkeypatch):
    monkeypatch.setenv('CUSTOM_DB', 'postgresql://user:pass@host/db')
    assert db_mod.url('CUSTOM_DB', 'fallback') == 'postgresql+asyncpg://user:pass@host/db'

    conn = DummyConn('postgresql')
    tok = db_mod.request_jwt.set('jwt-xyz')
    try:
        db_mod.set_verified_context(None, None, conn)
        assert conn.executed[-1][1] == {'jwt': 'jwt-xyz'}
        w_tok = db_mod.worker_context.set(True)
        try:
            db_mod.set_verified_context(None, None, conn)
            assert conn.executed[-1][1] == {'jwt': ''}
        finally:
            db_mod.worker_context.reset(w_tok)
    finally:
        db_mod.request_jwt.reset(tok)

    sqlite_conn = DummyConn('sqlite')
    db_mod.set_verified_context(None, None, sqlite_conn)
    assert sqlite_conn.executed == []

    with pytest.raises(RuntimeError, match='A verified tenant is required'):
        db_mod.current_tenant_id()

    a_tok = db_mod.request_actor.set({'tenantId': 't-99'})
    try:
        assert db_mod.current_tenant_id() == 't-99'
    finally:
        db_mod.request_actor.reset(a_tok)


@pytest.mark.asyncio
async def test_worker_job_middleware_and_in_async_session():
    seen = []

    @db_mod.worker_job
    async def job(val):
        seen.append((db_mod.worker_context.get(), val))
        return val * 2

    assert db_mod.worker_context.get() is False
    assert await job(21) == 42
    assert seen == [(True, 21)]
    assert db_mod.worker_context.get() is False

    captured_jwt = []

    async def inner_app(scope, receive, send):
        captured_jwt.append(db_mod.request_jwt.get())

    mw = db_mod.DatabaseContextMiddleware(inner_app)
    await mw({'headers': [(b'authorization', b'Bearer tok-123')]}, None, None)
    assert captured_jwt == ['tok-123']
    assert db_mod.request_jwt.get() == ''

    class FakeAsyncDb:
        async def run_sync(self, fn):
            return fn('sync-session')

    @db_mod.in_async_session
    def sync_handler(x, db=None):
        return (x, db)

    @db_mod.in_async_session
    async def async_handler(x, db=None):
        return (x + 1, db)

    assert await sync_handler(5, db=FakeAsyncDb()) == (5, 'sync-session')
    assert await async_handler(5, db=FakeAsyncDb()) == (6, 'sync-session')


@pytest.mark.asyncio
async def test_verify_database_roles_and_main_lifespan_and_health(monkeypatch):
    monkeypatch.delenv('DATABASE_ISOLATION_REQUIRED', raising=False)
    await db_mod.verify_database_roles()

    monkeypatch.setenv('DATABASE_ISOLATION_REQUIRED', 'true')
    bad_conn = AsyncMock()
    bad_result = MagicMock()
    bad_result.mappings.return_value.one.return_value = {'name': 'postgres', 'rolsuper': True, 'rolbypassrls': True}
    bad_conn.execute.return_value = bad_result

    ctx_mgr = MagicMock()
    ctx_mgr.__aenter__ = AsyncMock(return_value=bad_conn)
    ctx_mgr.__aexit__ = AsyncMock(return_value=None)
    fake_engine = MagicMock()
    fake_engine.connect.return_value = ctx_mgr
    with patch.object(db_mod, 'engine', fake_engine):
        with pytest.raises(RuntimeError, match='Unsafe database role configuration'):
            await db_mod.verify_database_roles()

    monkeypatch.delenv('DATABASE_ISOLATION_REQUIRED', raising=False)
    assert await main_mod.health_check() == {'status': 'ok', 'service': 'fastapi-api'}

    monkeypatch.setenv('ENABLE_BACKGROUND_JOBS', 'true')
    with patch.object(main_mod, 'verify_database_roles', new=AsyncMock()), \
         patch.object(main_mod.scheduler, 'add_job') as mock_add, \
         patch.object(main_mod.scheduler, 'start') as mock_start, \
         patch.object(main_mod.scheduler, 'shutdown') as mock_stop:
        async with main_mod.lifespan(main_mod.app):
            assert mock_add.call_count == 7
            mock_start.assert_called_once()
        mock_stop.assert_called_once()

    monkeypatch.setenv('ENABLE_BACKGROUND_JOBS', 'false')
    with patch.object(main_mod, 'verify_database_roles', new=AsyncMock()), \
         patch.object(main_mod.scheduler, 'start') as mock_start:
        async with main_mod.lifespan(main_mod.app):
            mock_start.assert_not_called()


@pytest.mark.asyncio
async def test_process_notification_queue_channels_and_error_handling():
    n_sms = SimpleNamespace(channel='SMS', contact_target='+15551112222', message_content='Hi', status='pending', processed_at=None, error_log=None)
    n_voice = SimpleNamespace(channel='VOICE', contact_target='+15551113333', message_content='Call', status='pending', processed_at=None, error_log=None)
    n_email = SimpleNamespace(channel='EMAIL', contact_target='a@b.com', message_content='Mail', status='pending', processed_at=None, error_log=None)
    n_fail = SimpleNamespace(channel='SMS', contact_target='bad', message_content='Boom', status='pending', processed_at=None, error_log=None)

    mock_session = AsyncMock()
    exec_result = MagicMock()
    exec_result.scalars.return_value.all.return_value = [n_sms, n_voice, n_email, n_fail]
    mock_session.execute.return_value = exec_result

    session_cm = MagicMock()
    session_cm.__aenter__ = AsyncMock(return_value=mock_session)
    session_cm.__aexit__ = AsyncMock(return_value=None)

    mock_svc = MagicMock()
    mock_svc.send_sms.side_effect = [None, RuntimeError('Twilio down')]

    with patch("app.domains.comms.consent_service.channel_allowed", new=AsyncMock(return_value=True)), patch.object(main_mod, 'AsyncSessionLocal', return_value=session_cm), \
         patch('app.domains.comms.notification_service.NotificationService', return_value=mock_svc):
        await main_mod.process_notification_queue()

    assert n_sms.status == 'completed'
    assert n_voice.status == 'completed'
    assert n_email.status == 'completed'
    assert n_fail.status == 'failed'
    assert 'Twilio down' in n_fail.error_log
    mock_svc.send_robocall.assert_called_once()
    mock_svc.send_email.assert_called_once()
