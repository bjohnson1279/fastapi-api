import os

base_dir = r'c:\Users\johns\DEV\servicing-crm\backends\fastapi-api\app'

os.makedirs(os.path.join(base_dir, 'models'), exist_ok=True)
with open(os.path.join(base_dir, 'models', 'all_models.py'), 'w') as f:
    f.write('''
from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime, Boolean, Enum
from sqlalchemy.orm import relationship
from app.core.database import Base
import enum
import datetime
import uuid
from sqlalchemy.dialects.postgresql import UUID

class Customer(Base):
    __tablename__ = 'customers'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String)
    
class Property(Base):
    __tablename__ = 'properties'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    address = Column(String)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'))

class Invoice(Base):
    __tablename__ = 'invoices'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    amount = Column(Float)
    status = Column(String)

class NotificationQueue(Base):
    __tablename__ = 'notification_queue'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    status = Column(String)
    message = Column(String)
''')

os.makedirs(os.path.join(base_dir, 'schemas'), exist_ok=True)
with open(os.path.join(base_dir, 'schemas', 'all_schemas.py'), 'w') as f:
    f.write('''
from pydantic import BaseModel
from typing import Optional, List
from uuid import UUID

class InvoiceSchema(BaseModel):
    id: UUID
    amount: float
    status: str
    class Config:
        orm_mode = True
''')

