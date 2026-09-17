import uuid
import enum
from sqlalchemy import Column, String, DateTime, ForeignKey, Numeric, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.core.database import Base

class TechStatus(str, enum.Enum):
    available = "available"
    en_route = "en_route"
    on_site = "on_site"
    off_duty = "off_duty"

class Technician(Base):
    __tablename__ = "technicians"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), unique=True, nullable=False)
    skills = Column(JSONB)
    status = Column(SQLEnum(TechStatus, name="tech_status"), default=TechStatus.off_duty)
    current_location_lat = Column(Numeric(10, 7))
    current_location_lng = Column(Numeric(10, 7))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
