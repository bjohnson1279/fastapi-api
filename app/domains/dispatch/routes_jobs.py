"""Authenticated adapters for the shared transactional job policy."""
import json
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor

router = APIRouter()

async def job_command(request: Request, db: AsyncSession, action: str, body: dict):
    tenant, actor = callback_actor(request.headers.get('authorization'))
    aliases = {'jobIds':'job_ids','jobId':'job_id','startLat':'start_lat','startLng':'start_lng','tenantId':'tenant_id','customerId':'customer_id','propertyId':'property_id','technicianId':'technician_id','scheduledStart':'scheduled_start','scheduledEnd':'scheduled_end','contractId':'contract_id'}
    body = {aliases.get(k,k):v for k,v in body.items()}
    try:
        value = (await db.execute(text('SELECT job_api(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))'), dict(action=action,tenant=tenant,actor=actor,body=json.dumps(body)))).scalar_one()
        await db.commit()
        return value
    except Exception as exc:
        await db.rollback()
        original = getattr(exc,'orig',exc)
        code = getattr(original,'sqlstate',None) or getattr(getattr(original,'__cause__',None),'sqlstate',None)
        status = {'P0400':400,'P0401':401,'P0403':403,'P0404':404,'P0409':409,'22P02':400,'22007':400,'23502':400,'23514':400}.get(code,500)
        raise HTTPException(status, 'Job operation failed' if status==500 else 'Job request denied or invalid') from None

async def payload(request: Request):
    try:
        value = await request.json()
        if not isinstance(value,dict): raise ValueError()
        return value
    except ValueError:
        raise HTTPException(400,'Object required') from None

@router.get('/')
async def list_jobs(request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'list',dict(request.query_params))

@router.get('/calendar')
async def get_jobs_calendar(request: Request, db: AsyncSession = Depends(get_db)):
    jobs = await job_command(request,db,'list',dict(request.query_params))
    return [dict(id=j['id'],title=j['customer']['name']+' - '+j['property']['address'],start=j['scheduled_start'],
        end=j['scheduled_end'] or (datetime.fromisoformat(j['scheduled_start'].replace('Z','+00:00'))+timedelta(hours=1)).isoformat(),
        status=j['status'],color={'completed':'#10b981','invoiced':'#10b981','in_progress':'#f59e0b','cancelled':'#ef4444'}.get(j['status'],'#3b82f6')) for j in jobs if j['scheduled_start']]

@router.post('/',status_code=201)
async def create_job(request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'create',await payload(request))

@router.patch('/{job_id}')
async def update_job(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'update',{**await payload(request),'id':job_id})

@router.post('/{job_id}/clock-in')
async def clock_in_job(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'clock_in',{'id':job_id})

@router.post('/{job_id}/clock-out')
async def clock_out_job(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'clock_out',{'id':job_id})
