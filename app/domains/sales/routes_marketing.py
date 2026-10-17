from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.core.database import get_db, in_async_session, current_tenant_id
from app.models.all_models import Campaign, AutomatedFollowup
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
