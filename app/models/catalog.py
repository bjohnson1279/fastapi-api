from ._schema import schema_table
"""Read mappings. catalog_api owns writes and immutable source snapshots."""
from sqlalchemy import Column,String,Integer,Text,DateTime,Date,LargeBinary
from sqlalchemy.dialects.postgresql import UUID,JSONB
from app.core.database import Base
class CatalogProduct(Base):
    __table__ = schema_table('catalog_products')
class CatalogVersion(Base):
    __table__ = schema_table('catalog_versions')
class CatalogDocument(Base):
    __table__ = schema_table('catalog_documents')
class CatalogEvent(Base):
    __table__ = schema_table('catalog_events')
class CatalogRequest(Base):
    __table__ = schema_table('catalog_requests')
