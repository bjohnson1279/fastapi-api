import uuid
import enum
from sqlalchemy import Column, String, DateTime, ForeignKey, Boolean, Integer, Date, Numeric, Enum as SQLEnum, Text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base

class ContractCadence(str, enum.Enum):
    ONE_TIME = "ONE_TIME"
    MONTHLY = "MONTHLY"
    BI_MONTHLY = "BI_MONTHLY"
    QUARTERLY = "QUARTERLY"
    SEMI_ANNUALLY = "SEMI_ANNUALLY"
    ANNUALLY = "ANNUALLY"

class ServiceContract(Base):
    __tablename__ = "service_contracts"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    property_id = Column(UUID(as_uuid=True), nullable=False)
    cadence = Column(SQLEnum(ContractCadence, name="contract_cadence"), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date)
    auto_renew = Column(Boolean, default=True)
    recurring_amount = Column(Numeric(10, 2))
    status = Column(String(50), default="active")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class LeadStatus(str, enum.Enum):
    NOT_HOME = "NOT_HOME"
    NOT_INTERESTED = "NOT_INTERESTED"
    PITCHED = "PITCHED"
    SOLD = "SOLD"

class CanvassPin(Base):
    __tablename__ = "canvass_pins"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    sales_rep_id = Column(UUID(as_uuid=True), nullable=False)
    lat = Column(Numeric(10, 7), nullable=False)
    lng = Column(Numeric(10, 7), nullable=False)
    address = Column(String(255))
    status = Column(SQLEnum(LeadStatus, name="lead_status"), nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class Commission(Base):
    __tablename__ = "commissions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    sales_rep_id = Column(UUID(as_uuid=True), nullable=False)
    job_id = Column(UUID(as_uuid=True))
    amount = Column(Numeric(10, 2), nullable=False)
    type = Column(String(50), nullable=False)
    is_clawed_back = Column(Boolean, default=False)
    clawback_reason = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class ContactLog(Base):
    __tablename__ = "contact_logs"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    user_id = Column(UUID(as_uuid=True))
    channel = Column(String(50), nullable=False)
    direction = Column(String(50), nullable=False)
    summary = Column(Text)
    chronological_timestamp = Column(DateTime(timezone=True), server_default=func.now())

class TrainingCourse(Base):
    __tablename__ = "training_courses"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    is_mandatory = Column(Boolean, default=False)
    validity_months = Column(Integer)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
