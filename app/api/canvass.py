from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.database import get_db
from app.models.all_models import CanvassPin

router = APIRouter()


@router.get("/pins")
async def get_canvass_pins(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(CanvassPin).options(selectinload(CanvassPin.sales_rep))
    )
    pins = result.scalars().all()
    return [
        {
            "id": str(p.id),
            "lat": float(p.lat),
            "lng": float(p.lng),
            "address": p.address,
            "status": p.status.value if p.status else None,
            "notes": p.notes,
            "salesRep": p.sales_rep.email if p.sales_rep else None,
            "createdAt": str(p.created_at) if p.created_at else None,
        }
        for p in pins
    ]
