from pydantic import BaseModel, UUID4
from typing import Optional, List
from datetime import datetime

class CampaignBase(BaseModel):
    name: str
    status: Optional[str] = "draft"
    budget: Optional[float] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

class CampaignCreate(CampaignBase):
    pass

class Campaign(CampaignBase):
    id: UUID4
    tenant_id: UUID4
    created_at: datetime
    updated_at: datetime
    
    class Config:
        orm_mode = True

class AutomatedFollowupBase(BaseModel):
    sequence_type: str
    scheduled_date: datetime

class AutomatedFollowupCreate(AutomatedFollowupBase):
    customer_id: UUID4
    campaign_id: Optional[UUID4] = None

class AutomatedFollowup(AutomatedFollowupBase):
    id: UUID4
    tenant_id: UUID4
    customer_id: UUID4
    campaign_id: Optional[UUID4]
    sent_status: str
    created_at: datetime
    updated_at: datetime
    
    class Config:
        orm_mode = True
