from app.domain.crm.email_address import EmailAddress
from app.domain.crm.phone_number import PhoneNumber
from app.domain.crm.address import Address
from app.domain.crm.health_score import HealthScore
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.property import Property
from app.domain.crm.customer import Customer
from app.domain.crm.events import CustomerPreferencesUpdatedEvent
from app.domain.crm.health_calculator import CustomerHealthScoreCalculator
from app.domain.crm.repositories import ICustomerRepository

__all__ = [
    "EmailAddress",
    "PhoneNumber",
    "Address",
    "HealthScore",
    "CommunicationPreferences",
    "Property",
    "Customer",
    "CustomerPreferencesUpdatedEvent",
    "CustomerHealthScoreCalculator",
    "ICustomerRepository",
]
