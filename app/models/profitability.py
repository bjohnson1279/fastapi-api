from ._schema import schema_table
"""Read mappings only. profitability_api owns all evidence writes."""
from sqlalchemy import Column,String,Integer,Numeric,Date,DateTime
from sqlalchemy.dialects.postgresql import UUID,JSONB
from app.core.database import Base
class JobCostPolicy(Base):
    __table__ = schema_table('job_cost_policies')
class JobCostEntry(Base):
    __table__ = schema_table('job_cost_entries')
class JobCostRequest(Base):
    __table__ = schema_table('job_cost_requests')
class JobCostSettingsEvent(Base):
    __table__ = schema_table('job_cost_settings_events')
