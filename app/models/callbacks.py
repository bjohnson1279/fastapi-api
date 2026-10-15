from ._schema import schema_table
"""Callback scalar mappings. PostgreSQL migration 022 owns domain constraints."""
import uuid
from sqlalchemy import Column, String, Integer, Text, DateTime, Numeric, Boolean, LargeBinary
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base


class WarrantyPolicyVersion(Base):
    __table__ = schema_table('warranty_policy_versions')


class ServiceCallback(Base):
    __table__ = schema_table('service_callbacks')


class CallbackVisit(Base):
    __table__ = schema_table('callback_visits')


class CallbackEvent(Base):
    __table__ = schema_table('callback_events')


class CallbackAttachment(Base):
    __table__ = schema_table('callback_attachments')
