from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import Campaign, AutomatedFollowup, Customer, User
from app.schemas.marketing import CampaignCreate, Campaign as CampaignSchema

router = APIRouter()

# Note: In a real implementation, you would use auth dependencies 
# to get the current tenant_id. Here we stub it out.
def get_current_tenant_id():
    return current_tenant_id()

@router.get("/campaigns", response_model=List[CampaignSchema])
@in_async_session
def read_campaigns(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    campaigns = db.query(Campaign).offset(skip).limit(limit).all()
    return campaigns

@router.post("/campaigns", response_model=CampaignSchema)
@in_async_session
def create_campaign(campaign: CampaignCreate, db: Session = Depends(get_db)):
    db_camp = Campaign(**campaign.dict(), tenant_id=get_current_tenant_id())
    db.add(db_camp)
    db.commit()
    db.refresh(db_camp)
    return db_camp


@router.get("/campaigns/{campaign_id}", response_model=CampaignSchema)
@in_async_session
def read_campaign(campaign_id: UUID, db: Session = Depends(get_db)):
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id, Campaign.tenant_id == get_current_tenant_id()).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


def _field(payload: dict, camel: str, snake: str):
    return payload.get(camel, payload.get(snake))


def _uuid(value, name: str, required: bool = True) -> Optional[UUID]:
    if value is None and not required:
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{name} must be a UUID")


@router.post("/followups", status_code=201)
@in_async_session
def schedule_followup(payload: Dict[str, Any] = Body(...), db: Session = Depends(get_db)):
    """Schedule an automated follow-up for one of the tenant's customers (same body as Express: camelCase or snake_case)."""
    tenant_id = get_current_tenant_id()
    customer_id = _uuid(_field(payload, "customerId", "customer_id"), "customerId")
    campaign_id = _uuid(_field(payload, "campaignId", "campaign_id"), "campaignId", required=False)
    sequence_type = _field(payload, "sequenceType", "sequence_type")
    if not isinstance(sequence_type, str) or not sequence_type.strip() or len(sequence_type) > 100:
        raise HTTPException(status_code=400, detail="sequenceType is required (at most 100 characters)")
    try:
        scheduled_date = datetime.fromisoformat(str(_field(payload, "scheduledDate", "scheduled_date")).replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="scheduledDate must be a date")

    customer = db.query(Customer.id).filter(Customer.id == customer_id, Customer.user.has(User.tenant_id == tenant_id)).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    if campaign_id and not db.query(Campaign.id).filter(Campaign.id == campaign_id, Campaign.tenant_id == tenant_id).first():
        raise HTTPException(status_code=404, detail="Campaign not found")

    followup = AutomatedFollowup(
        tenant_id=tenant_id,
        customer_id=customer_id,
        campaign_id=campaign_id,
        sequence_type=sequence_type.strip(),
        scheduled_date=scheduled_date,
    )
    db.add(followup)
    db.commit()
    db.refresh(followup)
    return {
        "id": str(followup.id) if followup.id else None,
        "tenantId": str(tenant_id),
        "customerId": str(customer_id),
        "campaignId": str(campaign_id) if campaign_id else None,
        "sequenceType": followup.sequence_type,
        "scheduledDate": scheduled_date.isoformat(),
        "sentStatus": followup.sent_status or "pending",
    }
