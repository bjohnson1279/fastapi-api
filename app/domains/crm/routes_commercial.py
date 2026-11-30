"""Authenticated commercial staff directory; policy lives in PostgreSQL."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

from app.models import commercial as commercial_models  # register read metadata

router = APIRouter()

async def command(request: Request, db: AsyncSession, action: str):
    tenant, actor = callback_actor(request.headers.get('authorization'))
    raw = await request.body() if request.method == 'POST' else b''
    if len(raw)>100000: raise HTTPException(413,'Request too large')
    try:
        body=json.loads(raw) if raw else dict(request.query_params)
        if not isinstance(body,dict): raise ValueError()
    except ValueError: raise HTTPException(400,'Object required') from None
    body.update(request.path_params)
    try:
        value=(await db.execute(text('SELECT commercial_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))'),dict(action=action,tenant=tenant,actor=actor,body=json.dumps(body)))).scalar_one()
        await db.commit()
        return value
    except Exception as exc:
        await db.rollback()
        original=getattr(exc,'orig',exc)
        code=getattr(original,'sqlstate',None) or getattr(getattr(original,'__cause__',None),'sqlstate',None)
        status={'P0400':400,'P0401':401,'P0403':403,'P0404':404,'P0409':409,'P0503':503,'22P02':400,'22007':400,'22008':400,'22023':400,'23502':400,'23514':400,'23505':409}.get(code,500)
        raise HTTPException(status,'Commercial operation failed' if status==500 else 'Commercial request denied or invalid; reload if it changed') from None

def register(method: str, path: str, action: str):
    async def endpoint(request: Request, response: Response, db: AsyncSession=Depends(get_db)):
        response.headers['Cache-Control']='no-store'
        return await command(request,db,action)
    router.add_api_route(path,endpoint,methods=[method],name='commercial_'+action+'_'+method)

for method,path,action in [
 ('GET','/settings','settings_read'),('POST','/settings','settings'),('GET','/options','options'),('GET','/','list'),('POST','/','create'),
 ('GET','/{id}','get'),('POST','/{id}','update'),('POST','/{id}/archive','archive'),('POST','/{id}/reopen','reopen'),
 ('GET','/{id}/sites','sites'),('POST','/{id}/sites','link_site'),('GET','/{id}/sites/{site_id}','site_get'),('POST','/{id}/sites/{site_id}','update_site'),
 ('POST','/{id}/sites/{site_id}/archive','archive_site'),('POST','/{id}/sites/{site_id}/reopen','reopen_site'),('POST','/{id}/sites/{site_id}/transfer','transfer_site'),
 ('GET','/{id}/contacts','contacts'),('POST','/{id}/contacts','save_contact'),('POST','/{id}/contacts/{contact_id}','save_contact'),
 ('POST','/{id}/contacts/{contact_id}/archive','archive_contact'),('GET','/{id}/events','events'),('GET','/{id}/summary','summary'),('GET','/{id}/billing-statement','billing_statement')]: register(method,path,action)
