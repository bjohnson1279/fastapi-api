import json
from unittest.mock import AsyncMock,MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.domains.dispatch import routes_jobs,routes_technicians
from app.core.database import get_db


def client(monkeypatch):
    monkeypatch.setattr(routes_jobs,'callback_actor',lambda _:('tenant','actor'))
    db=MagicMock();result=MagicMock()
    result.scalar_one.return_value={'items':[{'id':'one','status':'scheduled','scheduled_start':'2026-11-01','scheduled_end':None,'customer':{'name':'Client'},'property':{'address':'Site'}}],'limit':10,'has_more':True,'next_cursor':'next'}
    db.execute=AsyncMock(return_value=result);db.commit=AsyncMock();db.rollback=AsyncMock()
    async def dependency():yield db
    app=FastAPI();app.include_router(routes_jobs.router,prefix='/jobs');app.include_router(routes_technicians.router,prefix='/technicians');app.dependency_overrides[get_db]=dependency
    return TestClient(app),db


def test_list_uses_bounded_function_and_keeps_array_contract(monkeypatch):
    http,db=client(monkeypatch)
    response=http.get('/jobs/?limit=10&cursor=prior')
    assert response.status_code==200 and response.json()[0]['id']=='one'
    assert response.headers['x-next-cursor']=='next' and response.headers['x-has-more']=='true'
    assert 'job_page' in str(db.execute.call_args[0][0])
    assert json.loads(db.execute.call_args[0][1]['body'])=={'limit':'10','cursor':'prior'}


def test_calendar_preserves_query_bounds(monkeypatch):
    http,db=client(monkeypatch)
    response=http.get('/jobs/calendar?from=2026-11-01&through=2026-12-01')
    assert response.status_code==200
    assert db.execute.call_args[0][1]['action']=='calendar'
    assert json.loads(db.execute.call_args[0][1]['body'])['from']=='2026-11-01'


def test_schedule_overrides_spoofed_technician_before_pagination(monkeypatch):
    http,db=client(monkeypatch)
    assert http.get('/technicians/path-tech/schedule?technician_id=spoof&cursor=prior').status_code==200
    body=json.loads(db.execute.call_args[0][1]['body'])
    assert body=={'technician_id':'path-tech','status':'scheduled,in_progress','cursor':'prior'}
