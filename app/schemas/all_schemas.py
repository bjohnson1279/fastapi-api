
from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID

class InvoiceSchema(BaseModel):
    id: UUID
    amount: float
    status: str
    class Config:
        orm_mode = True
