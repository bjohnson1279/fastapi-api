from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional, Any, Dict
from pydantic import BaseModel
from datetime import datetime
import uuid

from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import Territory, DoNotKnockRecord, CanvassPin, User

router = APIRouter(prefix="/api/v1/sales/territories", tags=["Sales Territories"])


class TerritoryCreate(BaseModel):
    name: str
    description: Optional[str] = None
    assigned_rep_id: Optional[uuid.UUID] = None
    color: Optional[str] = "#3b82f6"
    polygon_coordinates: List[Any]
    quota_target: Optional[float] = 0.0


class TerritoryUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    assigned_rep_id: Optional[uuid.UUID] = None
    color: Optional[str] = None
    polygon_coordinates: Optional[List[Any]] = None
    quota_target: Optional[float] = None
    is_active: Optional[bool] = None


class DoNotKnockCreate(BaseModel):
    address: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    reason: Optional[str] = "Customer Request"
    territory_id: Optional[uuid.UUID] = None
    expires_at: Optional[datetime] = None


@router.get("")
@in_async_session
def get_territories(db: Session = Depends(get_db)):
    territories = db.query(Territory).options(
        joinedload(Territory.assigned_rep),
        joinedload(Territory.canvass_pins),
        joinedload(Territory.do_not_knock_records)
    ).order_by(Territory.created_at.desc()).all()

    result = []
    for t in territories:
        total_pins = len(t.canvass_pins)
        pitched = len([p for p in t.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "PITCHED"])
        sold = len([p for p in t.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "SOLD"])
        not_home = len([p for p in t.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "NOT_HOME"])
        not_interested = len([p for p in t.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "NOT_INTERESTED"])
        dnk_count = len([p for p in t.canvass_pins if p.is_do_not_knock]) + len(t.do_not_knock_records)
        conversion_rate = round((sold / pitched) * 100) if pitched > 0 else 0
        penetration_rate = round((sold / total_pins) * 100) if total_pins > 0 else 0

        result.append({
            "id": str(t.id),
            "name": t.name,
            "description": t.description,
            "assigned_rep_id": str(t.assigned_rep_id) if t.assigned_rep_id else None,
            "assigned_rep": {
                "id": str(t.assigned_rep.id),
                "email": t.assigned_rep.email
            } if t.assigned_rep else None,
            "color": t.color,
            "polygon_coordinates": t.polygon_coordinates,
            "quota_target": float(t.quota_target or 0.0),
            "is_active": t.is_active,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "stats": {
                "totalPins": total_pins,
                "pitched": pitched,
                "sold": sold,
                "notHome": not_home,
                "notInterested": not_interested,
                "dnkCount": dnk_count,
                "conversionRate": conversion_rate,
                "penetrationRate": penetration_rate
            }
        })

    return result


@router.get("/compliance/do-not-knock")
@in_async_session
def get_do_not_knock(db: Session = Depends(get_db)):
    records = db.query(DoNotKnockRecord).options(joinedload(DoNotKnockRecord.territory)).order_by(DoNotKnockRecord.created_at.desc()).all()
    return [{
        "id": str(r.id),
        "address": r.address,
        "lat": float(r.lat) if r.lat else None,
        "lng": float(r.lng) if r.lng else None,
        "reason": r.reason,
        "territory_id": str(r.territory_id) if r.territory_id else None,
        "territory": {"id": str(r.territory.id), "name": r.territory.name} if r.territory else None,
        "expires_at": r.expires_at.isoformat() if r.expires_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None
    } for r in records]


@router.post("/compliance/do-not-knock", status_code=201)
@in_async_session
def create_do_not_knock(data: DoNotKnockCreate, db: Session = Depends(get_db)):
    tenant_id = uuid.UUID(current_tenant_id())

    record = DoNotKnockRecord(
        tenant_id=tenant_id,
        address=data.address,
        lat=data.lat,
        lng=data.lng,
        reason=data.reason,
        territory_id=data.territory_id,
        expires_at=data.expires_at,
        created_at=datetime.utcnow()
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.delete("/compliance/do-not-knock/{id}")
@in_async_session
def delete_do_not_knock(id: uuid.UUID, db: Session = Depends(get_db)):
    record = db.query(DoNotKnockRecord).filter(DoNotKnockRecord.id == id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Do Not Knock record not found")
    db.delete(record)
    db.commit()
    return {"success": True, "message": "Do Not Knock restriction removed"}


@router.get("/{id}")
@in_async_session
def get_territory(id: uuid.UUID, db: Session = Depends(get_db)):
    territory = db.query(Territory).options(
        joinedload(Territory.assigned_rep),
        joinedload(Territory.canvass_pins),
        joinedload(Territory.do_not_knock_records)
    ).filter(Territory.id == id).first()

    if not territory:
        raise HTTPException(status_code=404, detail="Territory not found")

    return {
        "id": str(territory.id),
        "name": territory.name,
        "description": territory.description,
        "assigned_rep": {
            "id": str(territory.assigned_rep.id),
            "email": territory.assigned_rep.email
        } if territory.assigned_rep else None,
        "color": territory.color,
        "polygon_coordinates": territory.polygon_coordinates,
        "quota_target": float(territory.quota_target or 0.0),
        "is_active": territory.is_active,
        "canvass_pins": [{
            "id": str(p.id),
            "lat": float(p.lat),
            "lng": float(p.lng),
            "status": str(p.status.value if hasattr(p.status, 'value') else p.status),
            "is_do_not_knock": p.is_do_not_knock
        } for p in territory.canvass_pins],
        "do_not_knock_records": [{
            "id": str(r.id),
            "address": r.address,
            "reason": r.reason
        } for r in territory.do_not_knock_records]
    }


@router.post("", status_code=201)
@in_async_session
def create_territory(data: TerritoryCreate, db: Session = Depends(get_db)):
    tenant_id = uuid.UUID(current_tenant_id())

    territory = Territory(
        tenant_id=tenant_id,
        name=data.name,
        description=data.description,
        assigned_rep_id=data.assigned_rep_id,
        color=data.color or "#3b82f6",
        polygon_coordinates=data.polygon_coordinates,
        quota_target=data.quota_target or 0.0,
        is_active=True,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )
    db.add(territory)
    db.commit()
    db.refresh(territory)
    return territory


@router.put("/{id}")
@in_async_session
def update_territory(id: uuid.UUID, data: TerritoryUpdate, db: Session = Depends(get_db)):
    territory = db.query(Territory).filter(Territory.id == id).first()
    if not territory:
        raise HTTPException(status_code=404, detail="Territory not found")

    if data.name is not None:
        territory.name = data.name
    if data.description is not None:
        territory.description = data.description
    if data.assigned_rep_id is not None:
        territory.assigned_rep_id = data.assigned_rep_id
    if data.color is not None:
        territory.color = data.color
    if data.polygon_coordinates is not None:
        territory.polygon_coordinates = data.polygon_coordinates
    if data.quota_target is not None:
        territory.quota_target = data.quota_target
    if data.is_active is not None:
        territory.is_active = data.is_active

    territory.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(territory)
    return territory


@router.delete("/{id}")
@in_async_session
def delete_territory(id: uuid.UUID, db: Session = Depends(get_db)):
    territory = db.query(Territory).filter(Territory.id == id).first()
    if not territory:
        raise HTTPException(status_code=404, detail="Territory not found")
    db.delete(territory)
    db.commit()
    return {"success": True, "message": "Territory deleted successfully"}


@router.get("/{id}/analytics")
@in_async_session
def get_territory_analytics(id: uuid.UUID, db: Session = Depends(get_db)):
    territory = db.query(Territory).options(
        joinedload(Territory.assigned_rep),
        joinedload(Territory.canvass_pins),
        joinedload(Territory.do_not_knock_records)
    ).filter(Territory.id == id).first()

    if not territory:
        raise HTTPException(status_code=404, detail="Territory not found")

    total_knocked = len(territory.canvass_pins)
    sold = len([p for p in territory.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "SOLD"])
    pitched = len([p for p in territory.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "PITCHED"])
    not_home = len([p for p in territory.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "NOT_HOME"])
    not_interested = len([p for p in territory.canvass_pins if str(p.status.value if hasattr(p.status, 'value') else p.status) == "NOT_INTERESTED"])
    dnk = len(territory.do_not_knock_records)

    quota = float(territory.quota_target or 0.0)
    quota_attainment = round((sold / quota) * 100) if quota > 0 else 100

    return {
        "territoryId": str(territory.id),
        "name": territory.name,
        "assignedRep": {
            "id": str(territory.assigned_rep.id),
            "email": territory.assigned_rep.email
        } if territory.assigned_rep else None,
        "quotaTarget": quota,
        "dealsClosed": sold,
        "quotaAttainmentPercent": quota_attainment,
        "totalDoorsKnocked": total_knocked,
        "leadsPitched": pitched,
        "notHomeCount": not_home,
        "notInterestedCount": not_interested,
        "doNotKnockCount": dnk,
        "penetrationRate": (sold / total_knocked) * 100 if total_knocked > 0 else 0
    }
