from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.domains.dispatch.routes_jobs import job_command, payload
router=APIRouter(prefix='/dispatch',tags=['Dispatch'])

@router.post('/optimize')
async def optimize_route(request: Request,db: AsyncSession=Depends(get_db)):
    return await job_command(request,db,'optimize',await payload(request))
@router.post('/emergency')
async def emergency_dispatch(request: Request,db: AsyncSession=Depends(get_db)):
    return await job_command(request,db,'emergency',await payload(request))
@router.post('/auto-schedule')
async def auto_schedule(request: Request,db: AsyncSession=Depends(get_db)):
    return await job_command(request,db,'auto_schedule',{})
@router.post('/commit-schedule')
async def commit_schedule(request: Request,db: AsyncSession=Depends(get_db)):
    return await job_command(request,db,'commit_schedule',await payload(request))
