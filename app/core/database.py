import os
from contextvars import ContextVar
from functools import wraps
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, Session
from app.core.config import settings

request_jwt = ContextVar('database_request_jwt', default='')
request_actor = ContextVar('database_request_actor', default=None)
worker_context = ContextVar('database_worker_context', default=False)
def url(name, fallback):
    return os.getenv(name, fallback).replace('postgresql://', 'postgresql+asyncpg://', 1)

def get_pool_kwargs():
    is_lambda = os.getenv('RUNTIME_MODE', 'server').lower() == 'lambda'
    raw_max = os.getenv('DB_POOL_MAX')
    try:
        pool_size = int(raw_max) if raw_max else (2 if is_lambda else 10)
    except ValueError:
        pool_size = 2 if is_lambda else 10
    if pool_size <= 0:
        pool_size = 2 if is_lambda else 10
    return {
        'pool_size': pool_size,
        'max_overflow': 0 if is_lambda else 10,
        'pool_pre_ping': True,
    }

def _make_engine(db_url):
    kwargs = {'echo': False}
    if db_url.startswith('postgresql'):
        kwargs.update(get_pool_kwargs())
    return create_async_engine(db_url, **kwargs)

engine = _make_engine(settings.DATABASE_URL)
auth_engine = _make_engine(url('AUTH_DATABASE_URL', settings.DATABASE_URL))
worker_engine = _make_engine(url('WORKER_DATABASE_URL', settings.DATABASE_URL))

class TenantSession(Session):
    pass
@event.listens_for(TenantSession, 'after_begin')
def set_verified_context(session, transaction, connection):
    if connection.dialect.name == 'postgresql':
        connection.execute(text("SELECT set_config('app.jwt', :jwt, true)"), {'jwt': request_jwt.get() if not worker_context.get() else ''})

_application_sessions = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession, sync_session_class=TenantSession)
_worker_sessions = async_sessionmaker(worker_engine, expire_on_commit=False, class_=AsyncSession, sync_session_class=TenantSession)
AuthSessionLocal = async_sessionmaker(auth_engine, expire_on_commit=False, class_=AsyncSession)
def AsyncSessionLocal(*args, **kwargs):
    return (_worker_sessions if worker_context.get() else _application_sessions)(*args, **kwargs)
Base = declarative_base()
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

def worker_job(function):
    @wraps(function)
    async def wrapped(*args, **kwargs):
        flag = worker_context.set(True)
        try:
            return await function(*args, **kwargs)
        finally:
            worker_context.reset(flag)
    return wrapped

class DatabaseContextMiddleware:
    def __init__(self, app): self.app = app
    async def __call__(self, scope, receive, send):
        headers = dict(scope.get('headers', []))
        authorization = headers.get(b'authorization', b'').decode('latin-1')
        actor_token = request_actor.set(None)
        token = request_jwt.set(authorization[7:] if authorization.startswith('Bearer ') else '')
        try:
            await self.app(scope, receive, send)
        finally:
            request_jwt.reset(token)
            request_actor.reset(actor_token)

async def verify_database_roles():
    if os.getenv('DATABASE_ISOLATION_REQUIRED') != 'true': return
    checks = [(engine,'servicing_crm_runtime',False),(auth_engine,'servicing_crm_auth',False)]
    if os.getenv('ENABLE_BACKGROUND_JOBS', 'true').lower() != 'false':
        checks.append((worker_engine,'servicing_crm_worker',True))
    for database, name, bypass in checks:
        async with database.connect() as connection:
            row = (await connection.execute(text('SELECT current_user AS name, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user'))).mappings().one()
            if row['name'] != name or row['rolsuper'] or row['rolbypassrls'] != bypass:
                raise RuntimeError('Unsafe database role configuration')


def current_tenant_id():
    actor = request_actor.get()
    if not actor: raise RuntimeError('A verified tenant is required')
    return actor['tenantId']

def in_async_session(function):
    """Adapt legacy ORM query handlers without opening unscoped sync connections."""
    import asyncio
    if inspect_iscoroutine := asyncio.iscoroutinefunction(function):
        def _run_coro_sync(fn, *a, **kw):
            coro = fn(*a, **kw)
            try:
                while True:
                    coro.send(None)
            except StopIteration as stop:
                return stop.value
    @wraps(function)
    async def wrapped(*args, **kwargs):
        database = kwargs['db']
        if inspect_iscoroutine:
            return await database.run_sync(lambda sync: _run_coro_sync(function, *args, **dict(kwargs, db=sync)))
        return await database.run_sync(lambda sync: function(*args, **dict(kwargs, db=sync)))
    return wrapped
