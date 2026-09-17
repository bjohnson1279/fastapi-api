from pydantic import BaseModel
from typing import List, Optional
from uuid import UUID

class OptimizeRouteRequest(BaseModel):
    job_ids: List[UUID]
    start_lat: Optional[float] = None
    start_lng: Optional[float] = None

class EmergencyDispatchRequest(BaseModel):
    property_id: UUID
    job_id: UUID

class LocationUpdateRequest(BaseModel):
    lat: float
    lng: float
