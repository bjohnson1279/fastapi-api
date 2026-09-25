from pydantic import BaseModel, UUID4
from typing import Optional, List
from datetime import datetime

class InventoryItemBase(BaseModel):
    name: str
    sku: str
    quantity: Optional[int] = 0
    minimum_threshold: Optional[int] = 10
    unit_cost: Optional[float] = None
    location: Optional[str] = None

class InventoryItemCreate(InventoryItemBase):
    pass

class InventoryItem(InventoryItemBase):
    id: UUID4
    tenant_id: UUID4
    created_at: datetime
    updated_at: datetime
    
    class Config:
        orm_mode = True

class PurchaseOrderBase(BaseModel):
    item_id: UUID4
    quantity: int
    expected_delivery_date: Optional[datetime] = None

class PurchaseOrderCreate(PurchaseOrderBase):
    pass

class PurchaseOrder(PurchaseOrderBase):
    id: UUID4
    tenant_id: UUID4
    status: str
    created_at: datetime
    updated_at: datetime
    
    class Config:
        orm_mode = True
