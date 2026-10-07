from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from typing import List

from app.core.database import get_db
from app.models.all_models import Job
from app.schemas.job import JobCreate, JobResponse

router = APIRouter()

@router.get("/", response_model=List[JobResponse])
async def list_jobs(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Job))
    jobs = result.scalars().all()
    return jobs

@router.get("/calendar")
async def get_jobs_calendar(customer_id: str = None, db: AsyncSession = Depends(get_db)):
    query = select(Job).where(Job.scheduled_start.isnot(None))
    if customer_id:
        query = query.where(Job.customer_id == customer_id)
        
    result = await db.execute(
        query.options(selectinload(Job.customer), selectinload(Job.property))
    )
    jobs = result.scalars().all()
    calendar_events = []
    for job in jobs:
        color = '#3b82f6'
        if job.status == 'completed' or job.status == 'invoiced': color = '#10b981'
        if job.status == 'in_progress': color = '#f59e0b'
        if job.status == 'cancelled': color = '#ef4444'
        
        # calculate end time (1 hr by default if not set)
        end_time = job.scheduled_end
        if not end_time and job.scheduled_start:
            import datetime
            end_time = job.scheduled_start + datetime.timedelta(hours=1)
            
        calendar_events.append({
            "id": str(job.id),
            "title": f"{job.customer.name} - {job.property.address}",
            "start": job.scheduled_start,
            "end": end_time,
            "status": job.status,
            "color": color
        })
    return calendar_events

@router.post("/", response_model=JobResponse, status_code=201)
async def create_job(job_in: JobCreate, db: AsyncSession = Depends(get_db)):
    new_job = Job(**job_in.model_dump())
    db.add(new_job)
    await db.commit()
    await db.refresh(new_job)
    await db.refresh(new_job)
    return new_job

@router.post("/{job_id}/clock-in", response_model=JobResponse)
async def clock_in_job(job_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Job).where(Job.id == job_id))
    job = result.scalars().first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job.actual_arrival = datetime.now(timezone.utc)
    job.status = 'in_progress'
    await db.commit()
    await db.refresh(job)
    return job

@router.post("/{job_id}/clock-out", response_model=JobResponse)
async def clock_out_job(job_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Job).where(Job.id == job_id))
    job = result.scalars().first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    
    job.actual_departure = datetime.now(timezone.utc)
    if job.actual_arrival:
        arr = job.actual_arrival.replace(tzinfo=timezone.utc) if job.actual_arrival.tzinfo is None else job.actual_arrival
        dep = job.actual_departure.replace(tzinfo=timezone.utc) if job.actual_departure.tzinfo is None else job.actual_departure
        diff = dep - arr
        job.on_site_time_minutes = int(diff.total_seconds() / 60)

    job.status = 'completed'
    await db.commit()
    await db.refresh(job)
    return job
