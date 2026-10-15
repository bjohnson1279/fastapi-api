from ._schema import schema_table
"""Read mappings. PostgreSQL device_api owns lifecycle writes and constraints."""
from sqlalchemy import Column,String,Integer,Text,DateTime,Boolean,Numeric
from sqlalchemy.dialects.postgresql import UUID,JSONB
from app.core.database import Base
class PropertyDevice(Base):
    __table__ = schema_table('property_devices')
class DeviceLocation(Base):
    __table__ = schema_table('device_locations')
class DeviceEvent(Base):
    __table__ = schema_table('device_events')
class DeviceRequest(Base):
    __table__ = schema_table('device_requests')
