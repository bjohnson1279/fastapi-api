from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db, in_async_session
from app.models.all_models import Customer, User, Property, ServiceContract, Job, ContactLog, InternalNote
from app.application.crm.use_cases import (
    GetCustomerListUseCase,
    GetCustomerProfileUseCase,
    UpdateCustomerPreferencesUseCase,
    CalculateCustomerHealthScoreUseCase
)

router = APIRouter()


@router.get("/")
async def get_customers(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Customer).where(Customer.user.has(User.tenant_id == request.state.tenant_id)).options(
            selectinload(Customer.user),
            selectinload(Customer.properties)
        )
    )
    customers = result.scalars().all()
    return [
        {
            "id": str(c.id),
            "name": c.name,
            "email": c.user.email if c.user else None,
            "propertyCount": len(c.properties) if c.properties else 0,
            "createdAt": str(c.created_at) if c.created_at else None,
        }
        for c in customers
    ]


@router.get("/{customer_id}")
async def get_customer_360(customer_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Customer).where(Customer.id == customer_id, Customer.user.has(User.tenant_id == request.state.tenant_id)).options(
            selectinload(Customer.user),
            selectinload(Customer.properties),
            selectinload(Customer.contracts),
            selectinload(Customer.jobs).selectinload(Job.technician),
            selectinload(Customer.contact_logs).selectinload(ContactLog.user),
            selectinload(Customer.internal_notes).selectinload(InternalNote.author),
            selectinload(Customer.phones),
            selectinload(Customer.emails),
        )
    )
    c = result.scalars().first()
    if not c:
        raise HTTPException(404, 'Customer not found')

    timeline = []
    for log in (c.contact_logs or []):
        timeline.append({
            "type": "contact",
            "channel": log.channel,
            "direction": log.direction,
            "summary": log.summary,
            "timestamp": str(log.chronological_timestamp) if log.chronological_timestamp else None,
            "staffName": log.user.email if log.user else None,
        })
    for note in (c.internal_notes or []):
        timeline.append({
            "type": "note",
            "text": note.note_text,
            "isPinned": note.is_pinned,
            "timestamp": str(note.created_at) if note.created_at else None,
            "author": note.author.email if note.author else None,
        })
    timeline.sort(key=lambda x: x.get("timestamp") or "", reverse=True)

    return {
        "id": str(c.id),
        "name": c.name,
        "email": c.user.email if c.user else None,
        "properties": [
            {"id": str(p.id), "address": p.address, "city": p.city, "state": p.state, "zipCode": p.zip_code}
            for p in (c.properties or [])
        ],
        "contracts": [
            {"id": str(sc.id), "cadence": sc.cadence.value if sc.cadence else None, "status": sc.status, "recurringAmount": float(sc.recurring_amount) if sc.recurring_amount else 0}
            for sc in (c.contracts or [])
        ],
        "scheduledJobs": [
            {"id": str(j.id), "status": j.status.value if j.status else None, "scheduledStart": str(j.scheduled_start) if j.scheduled_start else None, "technician": j.technician.user_id if j.technician else None}
            for j in (c.jobs or []) if j.status and j.status.value in ('scheduled', 'in_progress')
        ],
        "phones": [{"id": str(p.id), "number": p.phone_number, "type": p.type, "isPrimary": p.is_primary, "receivesSms": p.receives_sms} for p in (c.phones or [])],
        "emails": [{"id": str(e.id), "address": e.email_address, "isPrimary": e.is_primary} for e in (c.emails or [])],
        "timeline": timeline,
    }


@router.get("/{customer_id}/preferences")
@in_async_session
async def get_customer_preferences(customer_id: str, request: Request, db: Session = Depends(get_db)):
    use_case = GetCustomerProfileUseCase(db)
    profile = await use_case.execute(customer_id, getattr(request.state, "tenant_id", None))
    if not profile:
        raise HTTPException(404, "Customer not found")
    return profile["preferences"]


@router.put("/{customer_id}/preferences")
@in_async_session
async def update_customer_preferences(customer_id: str, data: dict, request: Request, db: Session = Depends(get_db)):
    use_case = UpdateCustomerPreferencesUseCase(db)
    try:
        return await use_case.execute(customer_id, getattr(request.state, "tenant_id", None), data)
    except ValueError as e:
        raise HTTPException(404, str(e))
