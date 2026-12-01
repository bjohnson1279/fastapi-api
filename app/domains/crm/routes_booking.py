from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import get_db
from datetime import datetime, timedelta
from typing import Optional

router = APIRouter()
DEFAULT_SLOTS = ["08:00", "10:00", "12:00", "14:00"]


@router.get("/slots")
async def get_available_slots(
    date: str,
    tenantId: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """Return 2-hour booking slots for a given date with real technician-capacity overlap checks."""
    try:
        day_start = datetime.strptime(f"{date} 00:00", "%Y-%m-%d %H:%M")
    except ValueError:
        return [{"time": t, "available": True} for t in DEFAULT_SLOTS]

    day_end = day_start + timedelta(days=1)

    jobs_res = await db.execute(
        text(
            """
            SELECT scheduled_start, scheduled_end
            FROM jobs
            WHERE status <> 'cancelled'
              AND scheduled_start < :day_end
              AND scheduled_end > :day_start
              AND (:tenant_id IS NULL OR tenant_id::text = :tenant_id)
            """
        ),
        {"day_start": day_start, "day_end": day_end, "tenant_id": tenantId},
    )
    existing_jobs = jobs_res.fetchall() if hasattr(jobs_res, "fetchall") else []

    tech_res = await db.execute(
        text("SELECT COUNT(*) FROM technicians WHERE status <> 'off_duty'")
    )
    raw_cap = tech_res.scalar() if hasattr(tech_res, "scalar") else None
    capacity = int(raw_cap) if isinstance(raw_cap, int) and raw_cap > 0 else 1

    output = []
    for t in DEFAULT_SLOTS:
        slot_start = datetime.strptime(f"{date} {t}", "%Y-%m-%d %H:%M")
        slot_end = slot_start + timedelta(hours=2)
        overlapping = 0
        for row in existing_jobs:
            j_start = row[0] if isinstance(row, (tuple, list)) else getattr(row, "scheduled_start", None)
            j_end = row[1] if isinstance(row, (tuple, list)) else getattr(row, "scheduled_end", None)
            if isinstance(j_start, str):
                j_start = datetime.fromisoformat(j_start.replace("Z", "+00:00")).replace(tzinfo=None)
            if isinstance(j_end, str):
                j_end = datetime.fromisoformat(j_end.replace("Z", "+00:00")).replace(tzinfo=None)
            if j_start is not None:
                j_start = j_start.replace(tzinfo=None)
                j_end = (j_end.replace(tzinfo=None) if j_end is not None else j_start + timedelta(hours=2))
                if j_start < slot_end and j_end > slot_start:
                    overlapping += 1
        output.append({"time": t, "available": overlapping < capacity})
    return output


@router.post("/")
async def create_booking(data: dict, db: AsyncSession = Depends(get_db)):
    """Create a customer booking; auto-approve repeat customers as scheduled, new customers as draft."""
    date_str = data["date"]
    time_str = data["time"]
    start_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(hours=2)

    repeat_res = await db.execute(
        text(
            """
            SELECT (
                EXISTS (
                    SELECT 1 FROM jobs
                    WHERE tenant_id = :tenant_id
                      AND customer_id = :customer_id
                      AND status IN ('completed', 'invoiced')
                )
                OR EXISTS (
                    SELECT 1 FROM service_contracts
                    WHERE tenant_id = :tenant_id
                      AND customer_id = :customer_id
                      AND status = 'active'
                )
            ) AS is_repeat
            """
        ),
        {"tenant_id": data["tenantId"], "customer_id": data["customerId"]},
    )
    raw_repeat = repeat_res.scalar() if hasattr(repeat_res, "scalar") else False
    is_repeat = bool(raw_repeat)
    job_status = "scheduled" if is_repeat else "draft"

    await db.execute(
        text(
            """
            INSERT INTO jobs (id, tenant_id, customer_id, property_id, status, scheduled_start, scheduled_end, created_at, updated_at)
            VALUES (gen_random_uuid(), :tenant_id, :customer_id, :property_id, :status, :start, :end, NOW(), NOW())
            """
        ),
        {
            "tenant_id": data["tenantId"],
            "customer_id": data["customerId"],
            "property_id": data["propertyId"],
            "status": job_status,
            "start": start_dt,
            "end": end_dt,
        },
    )
    await db.commit()
    return {"status": "booked", "jobStatus": job_status, "autoApproved": is_repeat}
