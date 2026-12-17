from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import get_db
from datetime import datetime, timedelta
from typing import Optional
import os

router = APIRouter()
DEFAULT_SLOTS = ["08:00", "10:00", "12:00", "14:00"]


def _min_notice_hours() -> float:
    try:
        return max(0.0, float(os.getenv("BOOKING_MIN_NOTICE_HOURS", "24")))
    except ValueError:
        return 24.0


def _blackout_dates() -> set[str]:
    return {d.strip() for d in os.getenv("BOOKING_BLACKOUT_DATES", "").split(",") if d.strip()}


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


@router.post("/{job_id}/reschedule")
async def reschedule_booking(job_id: str, data: dict, db: AsyncSession = Depends(get_db)):
    """Reschedule an existing booking enforcing blackout dates and minimum notice window."""
    date_str = data.get("date")
    time_str = data.get("time")
    if not date_str or not time_str:
        raise HTTPException(status_code=400, detail="New date and time are required")
    if date_str in _blackout_dates():
        raise HTTPException(status_code=400, detail="Requested date is a blackout date")

    res = await db.execute(
        text("SELECT id, status, scheduled_start FROM jobs WHERE id = :id"),
        {"id": job_id},
    )
    row = res.first() if hasattr(res, "first") else None
    if not row:
        raise HTTPException(status_code=404, detail="Booking not found")

    status = row[1] if isinstance(row, (tuple, list)) else getattr(row, "status", "")
    sched_start = row[2] if isinstance(row, (tuple, list)) else getattr(row, "scheduled_start", None)
    if status in ("completed", "invoiced", "cancelled"):
        raise HTTPException(status_code=400, detail=f"Cannot reschedule a {status} booking")

    if isinstance(sched_start, str):
        sched_start = datetime.fromisoformat(sched_start.replace("Z", "+00:00")).replace(tzinfo=None)
    if sched_start is not None:
        sched_start = sched_start.replace(tzinfo=None)
        if sched_start - datetime.utcnow() < timedelta(hours=_min_notice_hours()):
            raise HTTPException(status_code=400, detail="Minimum notice period required to reschedule booking")

    start_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(hours=2)
    await db.execute(
        text("UPDATE jobs SET scheduled_start = :start, scheduled_end = :end, updated_at = NOW() WHERE id = :id"),
        {"id": job_id, "start": start_dt, "end": end_dt},
    )
    await db.commit()
    return {"id": job_id, "status": status, "scheduledStart": start_dt.isoformat(), "rescheduled": True}


@router.post("/{job_id}/cancel")
async def cancel_booking(job_id: str, db: AsyncSession = Depends(get_db)):
    """Cancel an existing booking enforcing minimum notice window."""
    res = await db.execute(
        text("SELECT id, status, scheduled_start FROM jobs WHERE id = :id"),
        {"id": job_id},
    )
    row = res.first() if hasattr(res, "first") else None
    if not row:
        raise HTTPException(status_code=404, detail="Booking not found")

    status = row[1] if isinstance(row, (tuple, list)) else getattr(row, "status", "")
    sched_start = row[2] if isinstance(row, (tuple, list)) else getattr(row, "scheduled_start", None)
    if status in ("completed", "invoiced", "cancelled"):
        raise HTTPException(status_code=400, detail=f"Cannot cancel a {status} booking")

    if isinstance(sched_start, str):
        sched_start = datetime.fromisoformat(sched_start.replace("Z", "+00:00")).replace(tzinfo=None)
    if sched_start is not None:
        sched_start = sched_start.replace(tzinfo=None)
        if sched_start - datetime.utcnow() < timedelta(hours=_min_notice_hours()):
            raise HTTPException(status_code=400, detail="Minimum notice period required to cancel booking")

    await db.execute(
        text("UPDATE jobs SET status = 'cancelled', updated_at = NOW() WHERE id = :id"),
        {"id": job_id},
    )
    await db.commit()
    return {"id": job_id, "status": "cancelled", "cancelled": True}
