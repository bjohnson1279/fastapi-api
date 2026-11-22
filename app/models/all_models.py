from ._enums import *  # Re-export established application enum names.
from ._schema import schema_table
from sqlalchemy import Column, String, Float, Integer, Boolean, Text, ForeignKey, DateTime, Date, Numeric, Enum as PgEnum
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base
import uuid
import enum
from datetime import datetime


# ── Enums ──


# ── Models ──
class Tenant(Base):
    __table__ = schema_table('tenants')
    users = relationship('User', back_populates='tenant')
    territories = relationship('Territory', back_populates='tenant')
    do_not_knock_records = relationship('DoNotKnockRecord', back_populates='tenant')
    chat_conversations = relationship('ChatConversation', back_populates='tenant')
    chat_messages = relationship('ChatMessage', back_populates='tenant')
    canned_responses = relationship('CannedResponse', back_populates='tenant')
    pest_risk_scores = relationship('PropertyPestRiskScore', back_populates='tenant')


class User(Base):
    __table__ = schema_table('users')
    tenant = relationship('Tenant', back_populates='users')
    technician = relationship('Technician', back_populates='user')
    customer = relationship('Customer', back_populates='user')
    certifications = relationship('EmployeeCertification', back_populates='user')
    canvass_pins = relationship('CanvassPin', back_populates='sales_rep')
    commissions = relationship('Commission', back_populates='sales_rep')
    contact_logs = relationship('ContactLog', back_populates='user')
    internal_notes = relationship('InternalNote', back_populates='author')
    onboarding_tasks = relationship('EmployeeOnboardingTask', back_populates='user')
    documents = relationship('EmployeeDocument', back_populates='user')
    notifications = relationship('Notification', back_populates='user')
    assigned_territories = relationship('Territory', back_populates='assigned_rep')
    assigned_chat_conversations = relationship('ChatConversation', back_populates='assigned_csr')


class Technician(Base):
    __table__ = schema_table('technicians')
    user = relationship('User', back_populates='technician')
    jobs = relationship('Job', back_populates='technician')
    routes = relationship('Route', back_populates='technician')
    restrictions = relationship('CustomerTechnicianRestriction', back_populates='technician')
    chemical_logs = relationship('ChemicalApplicationLog', back_populates='technician')


class Customer(Base):
    __table__ = schema_table('customers')
    user = relationship('User', back_populates='customer')
    properties = relationship('Property', back_populates='customer')
    jobs = relationship('Job', back_populates='customer')
    contracts = relationship('ServiceContract', back_populates='customer')
    contact_logs = relationship('ContactLog', back_populates='customer')
    internal_notes = relationship('InternalNote', back_populates='customer')
    restrictions = relationship('CustomerTechnicianRestriction', back_populates='customer')
    phones = relationship('CustomerPhone', back_populates='customer')
    emails = relationship('CustomerEmail', back_populates='customer')
    notification_queue = relationship('NotificationQueue', back_populates='customer')
    health_score = relationship('CustomerHealthScore', back_populates='customer')
    chat_conversations = relationship('ChatConversation', back_populates='customer')


class Property(Base):
    __table__ = schema_table('properties')
    customer = relationship('Customer', back_populates='properties')
    jobs = relationship('Job', back_populates='property')
    contracts = relationship('ServiceContract', back_populates='property')
    internal_notes = relationship('InternalNote', back_populates='property')
    pest_risk_scores = relationship('PropertyPestRiskScore', back_populates='property')


class ServiceContract(Base):
    __table__ = schema_table('service_contracts')
    customer = relationship('Customer', back_populates='contracts')
    property = relationship('Property', back_populates='contracts')
    jobs = relationship('Job', back_populates='contract')


class Job(Base):
    __table__ = schema_table('jobs')
    customer = relationship('Customer', back_populates='jobs')
    property = relationship('Property', back_populates='jobs')
    technician = relationship('Technician', back_populates='jobs')
    contract = relationship('ServiceContract', back_populates='jobs')
    invoices = relationship('Invoice', back_populates='job')
    commissions = relationship('Commission', back_populates='job')
    chemical_logs = relationship('ChemicalApplicationLog', back_populates='job')
    notification_queue = relationship('NotificationQueue', back_populates='job')


class Invoice(Base):
    __table__ = schema_table('invoices')
    job = relationship('Job', back_populates='invoices')
    payments = relationship('Payment', back_populates='invoice')


class Route(Base):
    __table__ = schema_table('routes')
    technician = relationship('Technician', back_populates='routes')


class Notification(Base):
    __table__ = schema_table('notifications')
    user = relationship('User', back_populates='notifications')


class TrainingCourse(Base):
    __table__ = schema_table('training_courses')
    certifications = relationship('EmployeeCertification', back_populates='course')


class EmployeeCertification(Base):
    __table__ = schema_table('employee_certifications')
    user = relationship('User', back_populates='certifications')
    course = relationship('TrainingCourse', back_populates='certifications')


class CanvassPin(Base):
    __table__ = schema_table('canvass_pins')
    sales_rep = relationship('User', back_populates='canvass_pins')
    territory = relationship('Territory', back_populates='canvass_pins')


class Commission(Base):
    __table__ = schema_table('commissions')
    sales_rep = relationship('User', back_populates='commissions')
    job = relationship('Job', back_populates='commissions')


class CustomerTechnicianRestriction(Base):
    __table__ = schema_table('customer_technician_restrictions')
    customer = relationship('Customer', back_populates='restrictions')
    technician = relationship('Technician', back_populates='restrictions')


class ChemicalApplicationLog(Base):
    __table__ = schema_table('chemical_application_logs')

    job = relationship('Job', back_populates='chemical_logs')
    technician = relationship('Technician', back_populates='chemical_logs')
    inventory_item = relationship('InventoryItem')


class ContactLog(Base):
    __table__ = schema_table('contact_logs')
    customer = relationship('Customer', back_populates='contact_logs')
    user = relationship('User', back_populates='contact_logs')


class InternalNote(Base):
    __table__ = schema_table('internal_notes')
    customer = relationship('Customer', back_populates='internal_notes')
    property = relationship('Property', back_populates='internal_notes')
    author = relationship('User', back_populates='internal_notes')


class OnboardingChecklist(Base):
    __table__ = schema_table('onboarding_checklists')
    tasks = relationship('EmployeeOnboardingTask', back_populates='checklist')


class EmployeeOnboardingTask(Base):
    __table__ = schema_table('employee_onboarding_tasks')
    user = relationship('User', back_populates='onboarding_tasks')
    checklist = relationship('OnboardingChecklist', back_populates='tasks')
    documents = relationship('EmployeeDocument', back_populates='task')


class EmployeeDocument(Base):
    __table__ = schema_table('employee_documents')
    user = relationship('User', back_populates='documents')
    task = relationship('EmployeeOnboardingTask', back_populates='documents')


class CustomerPhone(Base):
    __table__ = schema_table('customer_phones')
    customer = relationship('Customer', back_populates='phones')


class CustomerEmail(Base):
    __table__ = schema_table('customer_emails')
    customer = relationship('Customer', back_populates='emails')


class NotificationQueue(Base):
    __table__ = schema_table('notification_queue')
    customer = relationship('Customer', back_populates='notification_queue')
    job = relationship('Job', back_populates='notification_queue')


class Quote(Base):
    __table__ = schema_table('quotes')


class Payment(Base):
    __table__ = schema_table('payments')
    invoice = relationship('Invoice', back_populates='payments')


class ErpSyncLog(Base):
    __table__ = schema_table('erp_sync_logs')


class CustomerHealthScore(Base):
    __table__ = schema_table('customer_health_scores')
    customer = relationship('Customer', back_populates='health_score')

class ServiceAgreement(Base):
    __table__ = schema_table('service_agreements')

from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import UUID
import uuid
from datetime import datetime
from app.core.database import Base

class Campaign(Base):
    __table__ = schema_table('campaigns')
    

class AutomatedFollowup(Base):
    __table__ = schema_table('automated_followups')
    
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Numeric
from sqlalchemy.dialects.postgresql import UUID
import uuid
from datetime import datetime
from app.core.database import Base

class InventoryItem(Base):
    __table__ = schema_table('inventory_items')
    

class PurchaseOrder(Base):
    __table__ = schema_table('purchase_orders')
    


class Territory(Base):
    __table__ = schema_table('territories')


    tenant = relationship("Tenant", back_populates="territories")
    assigned_rep = relationship("User", back_populates="assigned_territories")
    canvass_pins = relationship("CanvassPin", back_populates="territory")
    do_not_knock_records = relationship("DoNotKnockRecord", back_populates="territory")


class DoNotKnockRecord(Base):
    __table__ = schema_table('do_not_knock_records')


    tenant = relationship("Tenant", back_populates="do_not_knock_records")
    territory = relationship("Territory", back_populates="do_not_knock_records")


class ChatConversation(Base):
    __table__ = schema_table('chat_conversations')


    tenant = relationship('Tenant', back_populates='chat_conversations')
    customer = relationship('Customer', back_populates='chat_conversations')
    assigned_csr = relationship('User', back_populates='assigned_chat_conversations')
    messages = relationship('ChatMessage', back_populates='conversation', cascade='all, delete-orphan', order_by='ChatMessage.created_at')


class ChatMessage(Base):
    __table__ = schema_table('chat_messages')


    tenant = relationship('Tenant', back_populates='chat_messages')
    conversation = relationship('ChatConversation', back_populates='messages')


class CannedResponse(Base):
    __table__ = schema_table('canned_responses')


    tenant = relationship('Tenant', back_populates='canned_responses')


class PropertyPestRiskScore(Base):
    __table__ = schema_table('property_pest_risk_scores')


    tenant = relationship('Tenant', back_populates='pest_risk_scores')
    property = relationship('Property', back_populates='pest_risk_scores')


from ._generated import PropertyPhoto

