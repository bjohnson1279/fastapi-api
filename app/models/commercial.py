from ._schema import schema_table
"""Read mappings. commercial_api owns directory writes."""
from sqlalchemy import Column,String,Text,Integer,Boolean,DateTime
from sqlalchemy.dialects.postgresql import UUID,JSONB
from app.core.database import Base
class CommercialAccount(Base):
    __table__ = schema_table('commercial_accounts')
class CommercialSite(Base):
    __table__ = schema_table('commercial_sites')
class CommercialContact(Base):
    __table__ = schema_table('commercial_contacts')
class CommercialEvent(Base):
    __table__ = schema_table('commercial_events')
class CommercialRequest(Base):
    __table__ = schema_table('commercial_requests')
