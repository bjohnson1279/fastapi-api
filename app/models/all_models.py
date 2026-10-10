from sqlalchemy import Column, String, Float, Integer, Boolean, Text, ForeignKey, DateTime, Date, Numeric, Enum as PgEnum
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import UUID, JSONB
from app.core.database import Base
import uuid
import enum
from datetime import datetime


# ── Enums ──
class UserRole(str, enum.Enum):
    SUPER_ADMIN = 'SUPER_ADMIN'
    DISPATCHER = 'DISPATCHER'
    TECHNICIAN = 'TECHNICIAN'
    CUSTOMER = 'CUSTOMER'
    DOOR_TO_DOOR_SALES = 'DOOR_TO_DOOR_SALES'
    CUSTOMER_SERVICE_REP = 'CUSTOMER_SERVICE_REP'
    MANAGER = 'MANAGER'


class TechStatus(str, enum.Enum):
    available = 'available'
    en_route = 'en_route'
    on_site = 'on_site'
    off_duty = 'off_duty'


class JobStatus(str, enum.Enum):
    draft = 'draft'
    scheduled = 'scheduled'
    in_progress = 'in_progress'
    completed = 'completed'
    invoiced = 'invoiced'
    cancelled = 'cancelled'


class LeadStatus(str, enum.Enum):
    NOT_HOME = 'NOT_HOME'
    NOT_INTERESTED = 'NOT_INTERESTED'
    PITCHED = 'PITCHED'
    SOLD = 'SOLD'


class ContractCadence(str, enum.Enum):
    ONE_TIME = 'ONE_TIME'
    MONTHLY = 'MONTHLY'
    BI_MONTHLY = 'BI_MONTHLY'
    QUARTERLY = 'QUARTERLY'
    SEMI_ANNUALLY = 'SEMI_ANNUALLY'
    ANNUALLY = 'ANNUALLY'


class QuoteStatus(str, enum.Enum):
    draft = 'draft'
    sent = 'sent'
    accepted = 'accepted'
    rejected = 'rejected'


class PaymentMethod(str, enum.Enum):
    credit_card = 'credit_card'
    cash = 'cash'
    check = 'check'
    ach = 'ach'


class PaymentStatus(str, enum.Enum):
    pending = 'pending'
    completed = 'completed'
    failed = 'failed'


class ErpProvider(str, enum.Enum):
    quickbooks = 'quickbooks'
    xero = 'xero'
    netsuite = 'netsuite'


# ── Models ──
class Tenant(Base):
    __tablename__ = 'tenants'
    callbacks_enabled = Column(Boolean, default=False, nullable=False)
    callback_hourly_labor_rate = Column(Numeric(10, 2))
    callback_timezone = Column(String(80), default='UTC', nullable=False)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(255), nullable=False)
    business_hours = Column(JSONB)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    users = relationship('User', back_populates='tenant')
    territories = relationship('Territory', back_populates='tenant')
    do_not_knock_records = relationship('DoNotKnockRecord', back_populates='tenant')
    chat_conversations = relationship('ChatConversation', back_populates='tenant')
    chat_messages = relationship('ChatMessage', back_populates='tenant')
    canned_responses = relationship('CannedResponse', back_populates='tenant')
    pest_risk_scores = relationship('PropertyPestRiskScore', back_populates='tenant')


class User(Base):
    __tablename__ = 'users'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(PgEnum(UserRole, name='user_role', create_type=False), nullable=False)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    tenant = relationship('Tenant', back_populates='users')
    technician = relationship('Technician', uselist=False, back_populates='user')
    customer = relationship('Customer', uselist=False, back_populates='user')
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
    __tablename__ = 'technicians'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    skills = Column(JSONB)
    status = Column(PgEnum(TechStatus, name='tech_status', create_type=False), default=TechStatus.off_duty)
    current_location_lat = Column(Numeric(10, 7))
    current_location_lng = Column(Numeric(10, 7))
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    user = relationship('User', back_populates='technician')
    jobs = relationship('Job', back_populates='technician')
    routes = relationship('Route', back_populates='technician')
    restrictions = relationship('CustomerTechnicianRestriction', back_populates='technician')
    chemical_logs = relationship('ChemicalApplicationLog', back_populates='technician')


class Customer(Base):
    __tablename__ = 'customers'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    name = Column(String(255), nullable=False)
    billing_preferences = Column(JSONB)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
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
    health_score = relationship('CustomerHealthScore', uselist=False, back_populates='customer')
    chat_conversations = relationship('ChatConversation', back_populates='customer')


class Property(Base):
    __tablename__ = 'properties'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    address = Column(String(255), nullable=False)
    city = Column(String(100))
    state = Column(String(100))
    zip_code = Column(String(20))
    lat = Column(Numeric(10, 7), default=39.7817)
    lng = Column(Numeric(10, 7), default=-89.6501)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='properties')
    jobs = relationship('Job', back_populates='property')
    contracts = relationship('ServiceContract', back_populates='property')
    internal_notes = relationship('InternalNote', back_populates='property')
    pest_risk_scores = relationship('PropertyPestRiskScore', back_populates='property')


class ServiceContract(Base):
    __tablename__ = 'service_contracts'
    warranty_policy_id = Column(UUID(as_uuid=True))
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id'), nullable=False)
    cadence = Column(PgEnum(ContractCadence, name='contract_cadence', create_type=False), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date)
    auto_renew = Column(Boolean, default=True)
    recurring_amount = Column(Numeric(10, 2))
    status = Column(String(50), default='active')
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='contracts')
    property = relationship('Property', back_populates='contracts')
    jobs = relationship('Job', back_populates='contract')


class Job(Base):
    __tablename__ = 'jobs'
    warranty_policy_id = Column(UUID(as_uuid=True))
    source_job_id = Column(UUID(as_uuid=True))
    purpose = Column(String(20), default='standard', nullable=False)
    billing_disposition = Column(String(20), default='standard', nullable=False)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id'), nullable=False)
    technician_id = Column(UUID(as_uuid=True), ForeignKey('technicians.id'))
    contract_id = Column(UUID(as_uuid=True), ForeignKey('service_contracts.id'))
    status = Column(PgEnum(JobStatus, name='job_status', create_type=False), default=JobStatus.draft)
    scheduled_start = Column(DateTime(timezone=True))
    scheduled_end = Column(DateTime(timezone=True))
    actual_arrival = Column(DateTime(timezone=True))
    actual_departure = Column(DateTime(timezone=True))
    drive_time_minutes = Column(Integer)
    on_site_time_minutes = Column(Integer)
    required_skills = Column(JSONB)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='jobs')
    property = relationship('Property', back_populates='jobs')
    technician = relationship('Technician', back_populates='jobs')
    contract = relationship('ServiceContract', back_populates='jobs')
    invoices = relationship('Invoice', back_populates='job')
    commissions = relationship('Commission', back_populates='job')
    chemical_logs = relationship('ChemicalApplicationLog', back_populates='job')
    notification_queue = relationship('NotificationQueue', back_populates='job')


class Invoice(Base):
    __tablename__ = 'invoices'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey('jobs.id'), nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    status = Column(String(50), default='unpaid')
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    job = relationship('Job', back_populates='invoices')
    payments = relationship('Payment', back_populates='invoice')


class Route(Base):
    __tablename__ = 'routes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    technician_id = Column(UUID(as_uuid=True), ForeignKey('technicians.id'), nullable=False)
    manifest = Column(JSONB, nullable=False)
    date = Column(Date, nullable=False)
    expected_travel_time_mins = Column(Integer)
    total_distance_miles = Column(Numeric(10, 2))
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    technician = relationship('Technician', back_populates='routes')


class Notification(Base):
    __tablename__ = 'notifications'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    type = Column(String(50), nullable=False)
    channel = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    sent_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True))
    user = relationship('User', back_populates='notifications')


class TrainingCourse(Base):
    __tablename__ = 'training_courses'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    is_mandatory = Column(Boolean, default=False)
    validity_months = Column(Integer)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    certifications = relationship('EmployeeCertification', back_populates='course')


class EmployeeCertification(Base):
    __tablename__ = 'employee_certifications'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    course_id = Column(UUID(as_uuid=True), ForeignKey('training_courses.id'), nullable=False)
    completed_at = Column(DateTime(timezone=True))
    expires_at = Column(DateTime(timezone=True))
    status = Column(String(50), default='active')
    created_at = Column(DateTime(timezone=True))
    user = relationship('User', back_populates='certifications')
    course = relationship('TrainingCourse', back_populates='certifications')


class CanvassPin(Base):
    __tablename__ = 'canvass_pins'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    sales_rep_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    territory_id = Column(UUID(as_uuid=True), ForeignKey('territories.id'))
    is_do_not_knock = Column(Boolean, default=False)
    lat = Column(Numeric(10, 7), nullable=False)
    lng = Column(Numeric(10, 7), nullable=False)
    address = Column(String(255))
    status = Column(PgEnum(LeadStatus, name='lead_status', create_type=False), nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    sales_rep = relationship('User', back_populates='canvass_pins')
    territory = relationship('Territory', back_populates='canvass_pins')


class Commission(Base):
    __tablename__ = 'commissions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    sales_rep_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey('jobs.id'))
    amount = Column(Numeric(10, 2), nullable=False)
    type = Column(String(50), nullable=False)
    is_clawed_back = Column(Boolean, default=False)
    clawback_reason = Column(Text)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    sales_rep = relationship('User', back_populates='commissions')
    job = relationship('Job', back_populates='commissions')


class CustomerTechnicianRestriction(Base):
    __tablename__ = 'customer_technician_restrictions'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    technician_id = Column(UUID(as_uuid=True), ForeignKey('technicians.id'), nullable=False)
    reason = Column(Text)
    created_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='restrictions')
    technician = relationship('Technician', back_populates='restrictions')


class ChemicalApplicationLog(Base):
    __tablename__ = 'chemical_application_logs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey('jobs.id'), nullable=False)
    technician_id = Column(UUID(as_uuid=True), ForeignKey('technicians.id'), nullable=False)
    chemical_name = Column(String(255), nullable=False)
    quantity_used = Column(Numeric(10, 2), nullable=False)
    unit = Column(String(50), nullable=False)
    target_pests = Column(JSONB)
    weather_conditions = Column(JSONB)
    applied_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    photo_url = Column(String(500), nullable=True)
    inventory_item_id = Column(UUID(as_uuid=True), ForeignKey('inventory_items.id'), nullable=True)
    epa_registration_no = Column(String(100), nullable=True)

    job = relationship('Job', back_populates='chemical_logs')
    technician = relationship('Technician', back_populates='chemical_logs')
    inventory_item = relationship('InventoryItem')


class ContactLog(Base):
    __tablename__ = 'contact_logs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'))
    channel = Column(String(50), nullable=False)
    direction = Column(String(50), nullable=False)
    summary = Column(Text)
    chronological_timestamp = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='contact_logs')
    user = relationship('User', back_populates='contact_logs')


class InternalNote(Base):
    __tablename__ = 'internal_notes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id'))
    author_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    is_pinned = Column(Boolean, default=False)
    note_text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='internal_notes')
    property = relationship('Property', back_populates='internal_notes')
    author = relationship('User', back_populates='internal_notes')


class OnboardingChecklist(Base):
    __tablename__ = 'onboarding_checklists'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    role = Column(PgEnum(UserRole, name='user_role', create_type=False), nullable=False)
    task_name = Column(String(255), nullable=False)
    description = Column(Text)
    requires_document = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True))
    tasks = relationship('EmployeeOnboardingTask', back_populates='checklist')


class EmployeeOnboardingTask(Base):
    __tablename__ = 'employee_onboarding_tasks'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    checklist_id = Column(UUID(as_uuid=True), ForeignKey('onboarding_checklists.id'), nullable=False)
    status = Column(String(50), default='pending')
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True))
    user = relationship('User', back_populates='onboarding_tasks')
    checklist = relationship('OnboardingChecklist', back_populates='tasks')
    documents = relationship('EmployeeDocument', back_populates='task')


class EmployeeDocument(Base):
    __tablename__ = 'employee_documents'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id'), nullable=False)
    task_id = Column(UUID(as_uuid=True), ForeignKey('employee_onboarding_tasks.id'))
    document_type = Column(String(100), nullable=False)
    file_path = Column(Text, nullable=False)
    uploaded_at = Column(DateTime(timezone=True))
    user = relationship('User', back_populates='documents')
    task = relationship('EmployeeOnboardingTask', back_populates='documents')


class CustomerPhone(Base):
    __tablename__ = 'customer_phones'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    phone_number = Column(String(20), nullable=False)
    type = Column(String(50), nullable=False)
    is_primary = Column(Boolean, default=False)
    receives_sms = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='phones')


class CustomerEmail(Base):
    __tablename__ = 'customer_emails'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    email_address = Column(String(255), nullable=False)
    is_primary = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='emails')


class NotificationQueue(Base):
    __tablename__ = 'notification_queue'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey('jobs.id'))
    channel = Column(String(50), nullable=False)
    contact_target = Column(String(255), nullable=False)
    message_content = Column(Text, nullable=False)
    status = Column(String(50), default='pending')
    error_log = Column(Text)
    scheduled_for = Column(DateTime(timezone=True))
    processed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='notification_queue')
    job = relationship('Job', back_populates='notification_queue')


class Quote(Base):
    __tablename__ = 'quotes'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id'), nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    status = Column(PgEnum(QuoteStatus, name='quote_status', create_type=False), default=QuoteStatus.draft)
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))


class Payment(Base):
    __tablename__ = 'payments'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id = Column(UUID(as_uuid=True), ForeignKey('invoices.id'))
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    method = Column(PgEnum(PaymentMethod, name='payment_method', create_type=False), nullable=False)
    status = Column(PgEnum(PaymentStatus, name='payment_status', create_type=False), default=PaymentStatus.pending)
    external_transaction_id = Column(String(255))
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))
    invoice = relationship('Invoice', back_populates='payments')


class ErpSyncLog(Base):
    __tablename__ = 'erp_sync_logs'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider = Column(PgEnum(ErpProvider, name='erp_provider', create_type=False), nullable=False)
    resource_type = Column(String(50), nullable=False)
    resource_id = Column(UUID(as_uuid=True), nullable=False)
    status = Column(String(50), nullable=False)
    error_message = Column(Text)
    sync_timestamp = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True))


class CustomerHealthScore(Base):
    __tablename__ = 'customer_health_scores'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    score = Column(Integer, nullable=False)
    risk_level = Column(String(50), nullable=False)
    factors = Column(JSONB)
    calculated_at = Column(DateTime(timezone=True))
    customer = relationship('Customer', back_populates='health_score')

class ServiceAgreement(Base):
    __tablename__ = 'service_agreements'
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id'), nullable=False)
    cadence = Column(PgEnum(ContractCadence, name='contract_cadence', create_type=False), nullable=False)
    start_date = Column(Date, nullable=False)
    recurring_amount = Column(Numeric(10, 2))
    pdf_path = Column(String(255))
    status = Column(String(50), default='draft')
    signature_data = Column(JSONB)
    signed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True))
    updated_at = Column(DateTime(timezone=True))

from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Numeric, Text
from sqlalchemy.dialects.postgresql import UUID
import uuid
from datetime import datetime
from app.core.database import Base

class Campaign(Base):
    __tablename__ = "campaigns"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    status = Column(String(50), default="draft")
    budget = Column(Numeric(10, 2))
    start_date = Column(DateTime)
    end_date = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class AutomatedFollowup(Base):
    __tablename__ = "automated_followups"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    campaign_id = Column(UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    sequence_type = Column(String(50))
    scheduled_date = Column(DateTime, nullable=False)
    sent_status = Column(String(50), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, Numeric
from sqlalchemy.dialects.postgresql import UUID
import uuid
from datetime import datetime
from app.core.database import Base

class InventoryItem(Base):
    __tablename__ = "inventory_items"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    sku = Column(String(100), nullable=False)
    quantity = Column(Integer, default=0)
    minimum_threshold = Column(Integer, default=10)
    unit_cost = Column(Numeric(10, 2))
    location = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    item_id = Column(UUID(as_uuid=True), ForeignKey("inventory_items.id", ondelete="CASCADE"), nullable=False)
    quantity = Column(Integer, nullable=False)
    status = Column(String(50), default="draft")
    expected_delivery_date = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Territory(Base):
    __tablename__ = "territories"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    assigned_rep_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    color = Column(String(50), default="#3b82f6")
    polygon_coordinates = Column(JSONB, nullable=False)
    quota_target = Column(Numeric(10, 2), default=0.00)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="territories")
    assigned_rep = relationship("User", back_populates="assigned_territories")
    canvass_pins = relationship("CanvassPin", back_populates="territory")
    do_not_knock_records = relationship("DoNotKnockRecord", back_populates="territory")


class DoNotKnockRecord(Base):
    __tablename__ = "do_not_knock_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    territory_id = Column(UUID(as_uuid=True), ForeignKey("territories.id"))
    address = Column(String(255), nullable=False)
    lat = Column(Numeric(10, 7))
    lng = Column(Numeric(10, 7))
    reason = Column(String(255), default="Customer Request")
    expires_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship("Tenant", back_populates="do_not_knock_records")
    territory = relationship("Territory", back_populates="do_not_knock_records")


class ChatConversation(Base):
    __tablename__ = 'chat_conversations'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    customer_id = Column(UUID(as_uuid=True), ForeignKey('customers.id', ondelete='CASCADE'), nullable=False)
    assigned_csr_id = Column(UUID(as_uuid=True), ForeignKey('users.id', ondelete='SET NULL'))
    status = Column(String(50), nullable=False, default='OPEN')
    subject = Column(String(255))
    last_message_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship('Tenant', back_populates='chat_conversations')
    customer = relationship('Customer', back_populates='chat_conversations')
    assigned_csr = relationship('User', back_populates='assigned_chat_conversations')
    messages = relationship('ChatMessage', back_populates='conversation', cascade='all, delete-orphan', order_by='ChatMessage.created_at')


class ChatMessage(Base):
    __tablename__ = 'chat_messages'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    conversation_id = Column(UUID(as_uuid=True), ForeignKey('chat_conversations.id', ondelete='CASCADE'), nullable=False)
    sender_type = Column(String(50), nullable=False)
    sender_id = Column(UUID(as_uuid=True))
    sender_name = Column(String(255))
    message_text = Column(Text, nullable=False)
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship('Tenant', back_populates='chat_messages')
    conversation = relationship('ChatConversation', back_populates='messages')


class CannedResponse(Base):
    __tablename__ = 'canned_responses'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    shortcut = Column(String(50), nullable=False)
    title = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False, default='GENERAL')
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship('Tenant', back_populates='canned_responses')


class PropertyPestRiskScore(Base):
    __tablename__ = 'property_pest_risk_scores'

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    property_id = Column(UUID(as_uuid=True), ForeignKey('properties.id', ondelete='CASCADE'), nullable=False)
    overall_risk_score = Column(Integer, nullable=False)
    risk_level = Column(String(50), nullable=False)
    primary_target_pest = Column(String(100), nullable=False)
    resurgence_probability = Column(Numeric(5, 2), nullable=False)
    days_to_projected_resurgence = Column(Integer, nullable=False)
    weather_risk_factor = Column(Numeric(5, 2), nullable=False, default=1.0)
    chemical_decay_factor = Column(Numeric(5, 2), nullable=False, default=1.0)
    seasonal_vector = Column(String(50), nullable=False)
    recommended_treatment = Column(Text, nullable=False)
    upsell_recommendation = Column(Text)
    calculated_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    tenant = relationship('Tenant', back_populates='pest_risk_scores')
    property = relationship('Property', back_populates='pest_risk_scores')



