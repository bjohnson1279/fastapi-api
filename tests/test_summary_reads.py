from unittest.mock import AsyncMock,MagicMock
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from app.core.database import get_db
from app.domains.analytics import routes


def setup(monkeypatch):
    monkeypatch.setattr(routes,'callback_actor',lambda _:('signed-tenant','signed-actor'))
    db=MagicMock();result=MagicMock();result.scalar_one.return_value={'mrr':250,'activeContracts':6}
    db.execute=AsyncMock(return_value=result);db.rollback=AsyncMock()
    async def dependency():yield db
    app=FastAPI();app.include_router(routes.router);app.dependency_overrides[get_db]=dependency
    return TestClient(app),db


def test_single_aggregate_and_existing_python_contract(monkeypatch):
    client,db=setup(monkeypatch);response=client.get('/dashboard')
    assert response.status_code==200 and response.json()=={'mrr':250,'activeContracts':6}
    assert response.headers['cache-control']=='no-store'
    db.execute.assert_awaited_once()
    query,params=db.execute.call_args.args
    assert 'dashboard_summary' in str(query) and ',true)' in str(query)
    assert params=={'tenant':'signed-tenant','actor':'signed-actor'}


def test_denied_identity_never_queries(monkeypatch):
    client,db=setup(monkeypatch)
    def deny(_):raise HTTPException(401,'Invalid token')
    monkeypatch.setattr(routes,'callback_actor',deny)
    assert client.get('/dashboard').status_code==401
    db.execute.assert_not_awaited()
