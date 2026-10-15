from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.dispatch.routes_jobs import job_command, payload
router = APIRouter()

@router.get('/')
async def get_technicians(request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'technicians',{})

@router.get('/{technician_id}/schedule')
async def get_technician_schedule(technician_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    jobs=await job_command(request,db,'list',{'technician_id':technician_id})
    return [dict(id=j['id'],status=j['status'],scheduledStart=j['scheduled_start'],scheduledEnd=j['scheduled_end'],customerName=j['customer']['name'],propertyAddress=j['property']['address']) for j in jobs if j['status'] in ('scheduled','in_progress')]

@router.patch('/{technician_id}/location')
async def update_location(technician_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await job_command(request,db,'location',{**await payload(request),'id':technician_id})
