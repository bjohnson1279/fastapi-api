# Generated from the shared SQL contract.

import enum

class AgreementStatus(str, enum.Enum):
    draft = 'draft'
    sent = 'sent'
    signed = 'signed'
    cancelled = 'cancelled'

class ContractCadence(str, enum.Enum):
    ONE_TIME = 'ONE_TIME'
    MONTHLY = 'MONTHLY'
    BI_MONTHLY = 'BI_MONTHLY'
    QUARTERLY = 'QUARTERLY'
    SEMI_ANNUALLY = 'SEMI_ANNUALLY'
    ANNUALLY = 'ANNUALLY'

class ErpProvider(str, enum.Enum):
    quickbooks = 'quickbooks'
    xero = 'xero'
    netsuite = 'netsuite'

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

class PaymentMethod(str, enum.Enum):
    credit_card = 'credit_card'
    cash = 'cash'
    check = 'check'
    ach = 'ach'

class PaymentStatus(str, enum.Enum):
    pending = 'pending'
    completed = 'completed'
    failed = 'failed'

class QuoteStatus(str, enum.Enum):
    draft = 'draft'
    sent = 'sent'
    accepted = 'accepted'
    rejected = 'rejected'

class TechStatus(str, enum.Enum):
    available = 'available'
    en_route = 'en_route'
    on_site = 'on_site'
    off_duty = 'off_duty'

class UserRole(str, enum.Enum):
    SUPER_ADMIN = 'SUPER_ADMIN'
    DISPATCHER = 'DISPATCHER'
    TECHNICIAN = 'TECHNICIAN'
    CUSTOMER = 'CUSTOMER'
    DOOR_TO_DOOR_SALES = 'DOOR_TO_DOOR_SALES'
    CUSTOMER_SERVICE_REP = 'CUSTOMER_SERVICE_REP'
    MANAGER = 'MANAGER'
