"""Callback scalar mappings. PostgreSQL migration 022 owns domain constraints."""
import uuid
from sqlalchemy import Column, String, Integer, Text, DateTime, Numeric, Boolean, LargeBinary
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base


class WarrantyPolicyVersion(Base):
    __tablename__ = 'warranty_policy_versions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String(120), nullable=False)
    version = Column(Integer, nullable=False)
    reporting_window_days = Column(Integer, nullable=False)
    covered_pests = Column(JSONB, nullable=False)
    exclusions = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class ServiceCallback(Base):
    __tablename__ = 'service_callbacks'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    customer_id = Column(UUID(as_uuid=True), nullable=False)
    property_id = Column(UUID(as_uuid=True), nullable=False)
    source_job_id = Column(UUID(as_uuid=True))
    contract_id = Column(UUID(as_uuid=True))
    pest_code = Column(String(80), nullable=False)
    description = Column(Text, nullable=False)
    preferred_availability = Column(Text, nullable=False)
    state = Column(String(30), nullable=False)
    coverage = Column(String(20), nullable=False)
    coverage_reason = Column(Text, nullable=False)
    policy_snapshot = Column(JSONB)
    billing_disposition = Column(String(20))
    quote_id = Column(UUID(as_uuid=True))
    assigned_csr_id = Column(UUID(as_uuid=True))
    reported_at = Column(DateTime(timezone=True), nullable=False)
    response_due_at = Column(DateTime(timezone=True), nullable=False)
    first_response_at = Column(DateTime(timezone=True))
    resolved_at = Column(DateTime(timezone=True))
    resolution_code = Column(String(80))
    resolution_summary = Column(Text)
    version = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)
    intake_key = Column(UUID(as_uuid=True), nullable=False)


class CallbackVisit(Base):
    __tablename__ = 'callback_visits'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    callback_id = Column(UUID(as_uuid=True), nullable=False)
    job_id = Column(UUID(as_uuid=True), nullable=False)
    sequence = Column(Integer, nullable=False)
    request_key = Column(UUID(as_uuid=True), nullable=False)
    findings = Column(Text)
    resolution_code = Column(String(80))
    summary = Column(Text)
    follow_up = Column(Boolean)
    outcome_key = Column(UUID(as_uuid=True))
    outcome_at = Column(DateTime(timezone=True))
    labor_rate_snapshot = Column(Numeric(10,2))
    material_cost = Column(Numeric(10,2))
    created_at = Column(DateTime(timezone=True), nullable=False)


class CallbackEvent(Base):
    __tablename__ = 'callback_events'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    callback_id = Column(UUID(as_uuid=True), nullable=False)
    actor_id = Column(UUID(as_uuid=True), nullable=False)
    action = Column(String(40), nullable=False)
    details = Column(JSONB, nullable=False)
    customer_message = Column(Text)
    created_at = Column(DateTime(timezone=True), nullable=False)


class CallbackAttachment(Base):
    __tablename__ = 'callback_attachments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), nullable=False)
    callback_id = Column(UUID(as_uuid=True), nullable=False)
    actor_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String(160), nullable=False)
    media_type = Column(String(30), nullable=False)
    data = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
