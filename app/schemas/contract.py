from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import date, datetime
from uuid import UUID
from app.models.all_models import ContractCadence

class ContractBase(BaseModel):
    tenant_id: UUID
    customer_id: UUID
    property_id: UUID
    cadence: ContractCadence
    start_date: date
    end_date: Optional[date] = None
    auto_renew: Optional[bool] = True
    recurring_amount: Optional[float] = None

class ContractCreate(ContractBase):
    pass

class ContractResponse(ContractBase):
    id: UUID
    status: str
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
