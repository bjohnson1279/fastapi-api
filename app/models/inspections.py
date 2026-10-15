from ._schema import schema_table
"""Read mappings; inspection_api owns writes, ownership and revision constraints."""
from sqlalchemy import Column, String, Integer, Text, DateTime, LargeBinary
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base

class Inspection(Base):
    __table__ = schema_table('inspections')

class InspectionRevision(Base):
    __table__ = schema_table('inspection_revisions')

class InspectionAttachment(Base):
    __table__ = schema_table('inspection_attachments')

class InspectionEvent(Base):
    __table__ = schema_table('inspection_events')

class InspectionRequest(Base):
    __table__ = schema_table('inspection_requests')
