"""Authenticated adapters for the shared transactional job policy."""
import json
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.crm.routes_callbacks import callback_actor
from app.domains.crm.post_service_survey import queue_post_service_survey

router = APIRouter()

async def job_command(request: Request, db: AsyncSession, action: str, body: dict):
    tenant, actor = callback_actor(request.headers.get('authorization'))
    aliases = {'jobIds':'job_ids','jobId':'job_id','startLat':'start_lat','startLng':'start_lng','tenantId':'tenant_id','customerId':'customer_id','propertyId':'property_id','technicianId':'technician_id','scheduledStart':'scheduled_start','scheduledEnd':'scheduled_end','contractId':'contract_id','activeOnly':'active_only','includeUnscheduled':'include_unscheduled'}
    body = {aliases.get(k,k):v for k,v in body.items()}
    try:
        function = 'job_page' if action in ('list','calendar') else 'job_api'
        value = (await db.execute(text('SELECT '+function+'(:action, CAST(:tenant AS uuid), CAST(:actor AS uuid), CAST(:body AS jsonb))'), dict(action=action,tenant=tenant,actor=actor,body=json.dumps(body)))).scalar_one()
        await db.commit()
    except Exception as exc:
        await db.rollback()
        original = getattr(exc,'orig',exc)
        code = getattr(original,'sqlstate',None) or getattr(getattr(original,'__cause__',None),'sqlstate',None)
        status = {'P0400':400,'P0401':401,'P0403':403,'P0404':404,'P0409':409,'22P02':400,'22007':400,'23502':400,'23514':400}.get(code,500)
        raise HTTPException(status, 'Job operation failed' if status==500 else 'Job request denied or invalid') from None
    # Feature #20: a job that this call completed gets its post-service survey.
    if action in ('update','clock_out') and isinstance(value,dict) and value.get('status')=='completed':
        await queue_post_service_survey(db, value.get('id'))
    return value

async def payload(request: Request):
    try:
        value = await request.json()
        if not isinstance(value,dict): raise ValueError()
        return value
    except ValueError:
        raise HTTPException(400,'Object required') from None

@router.get('/')
async def list_jobs(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    page = await job_command(request,db,'list',dict(request.query_params))
    page_headers(response,page)
    return page['items']

def page_headers(response: Response, page: dict):
    response.headers['Cache-Control']='no-store'
    response.headers['X-Page-Limit']=str(page['limit'])
    response.headers['X-Has-More']=str(page['has_more']).lower()
    response.headers['X-Next-Cursor']=page['next_cursor'] or ''

@router.get('/calendar')
async def get_jobs_calendar(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    page=await job_command(request,db,'calendar',dict(request.query_params))
    page_headers(response,page)
    return page['items']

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

@router.post('/{job_id}/signature')
async def record_job_signature(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'record_signature',{**await payload(request),'id':job_id})

@router.get('/{job_id}/signature')
async def get_job_signature(job_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'get_signature',{'id':job_id})
