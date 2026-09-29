from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.models.all_models import Technician, User, Job, JobStatus
from pydantic import BaseModel
from typing import Optional

router = APIRouter()


class LocationUpdate(BaseModel):
    lat: float
    lng: float


@router.get("/")
async def get_technicians(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Technician).options(selectinload(Technician.user))
    )
    techs = result.scalars().all()
    return [
        {
            "id": str(t.id),
            "userId": str(t.user_id),
            "email": t.user.email if t.user else None,
            "skills": t.skills,
            "status": t.status.value if t.status else None,
            "lat": float(t.current_location_lat) if t.current_location_lat else None,
            "lng": float(t.current_location_lng) if t.current_location_lng else None,
        }
        for t in techs
    ]


@router.get("/{technician_id}/schedule")
async def get_technician_schedule(technician_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Job).where(
            Job.technician_id == technician_id,
            Job.status.in_([JobStatus.scheduled, JobStatus.in_progress])
        ).options(
            selectinload(Job.customer),
            selectinload(Job.property)
        )
    )
    jobs = result.scalars().all()
    return [
        {
            "id": str(j.id),
            "status": j.status.value if j.status else None,
            "scheduledStart": str(j.scheduled_start) if j.scheduled_start else None,
            "scheduledEnd": str(j.scheduled_end) if j.scheduled_end else None,
            "customerName": j.customer.name if j.customer else None,
            "propertyAddress": j.property.address if j.property else None,
        }
        for j in jobs
    ]


@router.patch("/{technician_id}/location")
async def update_location(technician_id: str, body: LocationUpdate, db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(Technician).where(Technician.id == technician_id).values(
            current_location_lat=body.lat,
            current_location_lng=body.lng
        )
    )
    await db.commit()
    
    from app.domains.comms.event_bus import event_bus
    await event_bus.broadcast('tech_updated', {
        'technician_id': technician_id,
        'lat': body.lat,
        'lng': body.lng
    })
    
    return {"success": True}
