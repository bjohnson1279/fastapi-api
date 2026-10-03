from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.core.database import get_db
from datetime import datetime, timedelta

router = APIRouter()

@router.get("/slots")
async def get_available_slots(date: str, db: AsyncSession = Depends(get_db)):
    # Returns available 2-hour slots for a given date (YYYY-MM-DD)
    # 8 AM to 4 PM (8:00, 10:00, 12:00, 14:00)
    slots = ["08:00", "10:00", "12:00", "14:00"]
    # For a real implementation, we would check overlapping jobs in DB.
    # We will mock the availability check by just returning all as available.
    return [{"time": t, "available": True} for t in slots]

@router.post("/")
async def create_booking(data: dict, db: AsyncSession = Depends(get_db)):
    # data: tenantId, customerId, propertyId, date, time, notes
    date_str = data["date"]
    time_str = data["time"]
    start_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(hours=2)
    
    await db.execute(text("""
        INSERT INTO "Job" (id, tenant_id, customer_id, property_id, status, scheduled_start, scheduled_end, created_at, updated_at)
        VALUES (gen_random_uuid(), :tenant_id, :customer_id, :property_id, 'scheduled', :start, :end, NOW(), NOW())
    """), {
        "tenant_id": data["tenantId"],
        "customer_id": data["customerId"],
        "property_id": data["propertyId"],
        "start": start_dt,
        "end": end_dt
    })
    await db.commit()
    return {"status": "booked"}
