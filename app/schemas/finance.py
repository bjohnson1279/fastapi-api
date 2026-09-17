from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID
from datetime import datetime

class QuoteCreate(BaseModel):
    customer_id: UUID
    property_id: UUID
    total_amount: float

class QuoteResponse(BaseModel):
    id: UUID
    customer_id: UUID
    property_id: UUID
    total_amount: float
    status: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class PaymentCreate(BaseModel):
    invoice_id: Optional[UUID] = None
    customer_id: UUID
    amount: float
    method: str

class PaymentResponse(BaseModel):
    id: UUID
    invoice_id: Optional[UUID]
    customer_id: UUID
    amount: float
    method: str
    status: str
    external_transaction_id: Optional[str]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class ErpSyncRequest(BaseModel):
    provider: str
    resource_type: str
    resource_id: UUID
    payload: Optional[dict] = None

class ErpSyncResponse(BaseModel):
    id: UUID
    provider: str
    resource_type: str
    resource_id: UUID
    status: str
    error_message: Optional[str]
    sync_timestamp: datetime

    class Config:
        from_attributes = True
