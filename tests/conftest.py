import os
import pytest
from unittest.mock import patch, MagicMock

# 1. Override DATABASE_URL to avoid connecting to postgres:5432
os.environ["DATABASE_ISOLATION_REQUIRED"] = "false"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
# 2. Keep the APScheduler cron jobs out of tests. Each TestClient runs the app
#    lifespan, and re-adding the fixed job ids raises ConflictingIdError from the
#    second client on. Lifespan scheduling is covered with mocks in
#    test_main_and_database_core.py, which sets this variable itself.
os.environ["ENABLE_BACKGROUND_JOBS"] = "false"

from app.core.config import settings
settings.DATABASE_URL = "sqlite+aiosqlite:///:memory:"

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import get_db
import app.core.database as core_database


class MockResult:
    """Mock result object supporting mappings(), scalars(), fetchall(), etc."""
    def __init__(self, data=None):
        self._data = data if data is not None else []

    def mappings(self):
        return self

    def scalars(self):
        return self

    def all(self):
        return list(self._data)

    def first(self):
        return self._data[0] if self._data else None

    def fetchall(self):
        return list(self._data)

    def fetchone(self):
        return self._data[0] if self._data else None

    def scalar(self):
        if not self._data:
            return None
        item = self._data[0]
        if isinstance(item, (tuple, list)):
            return item[0]
        return item

    def scalar_one(self):
        return self.scalar()

    def __iter__(self):
        return iter(self._data)


class MockQuery:
    """Chainable mock SQLAlchemy Query for sync @in_async_session routes."""
    def __init__(self, session):
        self._session = session

    def filter(self, *args, **kwargs):
        return self

    def filter_by(self, *args, **kwargs):
        return self

    def options(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def offset(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def _pop(self):
        if self._session._results_queue:
            next_data = self._session._results_queue.pop(0)
            if isinstance(next_data, MockResult):
                return list(next_data._data)
            return list(next_data) if isinstance(next_data, (list, tuple)) else [next_data]
        return []

    def all(self):
        return self._pop()

    def first(self):
        items = self._pop()
        return items[0] if items else None

    def count(self):
        items = self._pop()
        if len(items) == 1 and isinstance(items[0], int):
            return items[0]
        return len(items)


class MockAsyncSession:
    """Mock async SQLAlchemy session for unit tests."""
    def __init__(self):
        self.executed_queries = []
        self.committed = False
        self.rolled_back = False
        self.added = []
        self._results_queue = []

    def queue_result(self, data):
        """Queue a specific result (list of dicts, tuples, or objects) for execute()."""
        self._results_queue.append(data)

    def set_results(self, *results):
        """Convenience method to queue one or multiple results."""
        for r in results:
            self._results_queue.append(r)

    async def execute(self, statement, params=None):
        self.executed_queries.append({"statement": statement, "params": params})
        if self._results_queue:
            next_data = self._results_queue.pop(0)
            if isinstance(next_data, MockResult):
                return next_data
            return MockResult(next_data)

        # Sensible defaults based on SQL query content
        stmt_str = str(statement)
        if "FROM survey_responses" in stmt_str and "SELECT nps_score" in stmt_str:
            return MockResult([(10,), (9,), (8,), (7,), (6,), (5,)])
        if "FROM surveys s" in stmt_str and "WHERE s.id = :sid" in stmt_str:
            sid = (params or {}).get("sid", "survey-1")
            if sid == "nonexistent":
                return MockResult([])
            return MockResult([{
                "id": sid,
                "tenant_id": "test-tenant",
                "customer_id": "test-customer",
                "job_id": "test-job",
                "technician_id": "test-tech",
                "status": "sent",
                "sent_at": "2026-10-01T10:00:00",
                "expires_at": "2026-10-08T10:00:00",
                "nps_score": 9,
                "comments": "Great service!",
                "responded_at": "2026-10-02T12:00:00",
                "customer_name": "Test Customer"
            }])
        if "FROM surveys s" in stmt_str:
            return MockResult([{
                "id": "survey-1",
                "customer_id": "cust-1",
                "job_id": "job-1",
                "technician_id": "tech-1",
                "status": "sent",
                "sent_at": "2026-10-01T10:00:00",
                "expires_at": "2026-10-08T10:00:00",
                "nps_score": 10,
                "comments": "Superb work!",
                "responded_at": "2026-10-02T12:00:00",
                "customer_name": "Alice Smith"
            }])

        return MockResult([])

    async def commit(self):
        self.committed = True

    async def rollback(self):
        self.rolled_back = True

    async def refresh(self, obj):
        pass

    def query(self, *args, **kwargs):
        return MockQuery(self)

    def add(self, obj):
        self.added.append(obj)

    async def close(self):
        pass

    async def run_sync(self, fn, *args, **kwargs):
        return fn(self, *args, **kwargs)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


@pytest.fixture
def mock_db_session():
    """Provides a fresh MockAsyncSession instance."""
    return MockAsyncSession()


@pytest.fixture(autouse=True)
def override_db(mock_db_session):
    """
    Autouse fixture that overrides get_db in FastAPI app.main
    and patches AsyncSessionLocal across modules to use the mock session.
    """
    async def _mock_get_db():
        yield mock_db_session

    app.dependency_overrides[get_db] = _mock_get_db

    patches = [
        patch("app.core.database.AsyncSessionLocal", side_effect=lambda: mock_db_session),
        patch("app.main.AsyncSessionLocal", side_effect=lambda: mock_db_session),
        patch("app.core.audit_middleware.AsyncSessionLocal", side_effect=lambda: mock_db_session),
        patch("app.core.usage_metering.AsyncSessionLocal", side_effect=lambda: mock_db_session),
    ]

    for p in patches:
        p.start()

    yield mock_db_session

    for p in patches:
        p.stop()

    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def client():
    """TestClient fixture with dependency overrides applied."""
    # Legacy handler tests isolate domain behavior from authentication. Session
    # security tests construct their own clients and exercise the real middleware.
    from unittest.mock import AsyncMock
    actor = {'id':'11111111-1111-4111-8111-111111111111', 'tenantId':'22222222-2222-4222-8222-222222222222', 'role':'MANAGER', 'email':'test@example.invalid'}
    with patch('app.core.auth.authenticate', AsyncMock(return_value=actor)):
        with TestClient(app) as test_client:
            yield test_client
