from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import datetime
from uuid import UUID
from app.models.all_models import JobStatus

class JobBase(BaseModel):
    tenant_id: UUID
    customer_id: UUID
    property_id: UUID
    technician_id: Optional[UUID] = None
    scheduled_start: Optional[datetime] = None
    scheduled_end: Optional[datetime] = None

class JobCreate(JobBase):
    pass

class JobResponse(JobBase):
    id: UUID
    status: JobStatus
    created_at: datetime
    updated_at: Optional[datetime] = None
    actual_arrival: Optional[datetime] = None
    actual_departure: Optional[datetime] = None
    drive_time_minutes: Optional[int] = None
    on_site_time_minutes: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)
