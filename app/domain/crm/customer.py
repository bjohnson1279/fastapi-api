from datetime import datetime, timezone
from typing import List, Optional
from app.domain.crm.email_address import EmailAddress
from app.domain.crm.phone_number import PhoneNumber
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.health_score import HealthScore
from app.domain.crm.property import Property
from app.domain.crm.events import CustomerPreferencesUpdatedEvent


class Customer:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        name: str,
        user_id: Optional[str] = None,
        email: Optional[EmailAddress] = None,
        phone: Optional[PhoneNumber] = None,
        properties: Optional[List[Property]] = None,
        preferences: Optional[CommunicationPreferences] = None,
        health_score: Optional[HealthScore] = None,
        created_at: Optional[datetime] = None
    ):
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("Customer name cannot be empty.")
        self.id = id
        self.tenant_id = tenant_id
        self.user_id = user_id
        self._name = name.strip()
        self._email = email
        self._phone = phone
        self._properties: List[Property] = list(properties or [])
        self._preferences = preferences or CommunicationPreferences()
        self._health_score = health_score
        self.created_at = created_at or datetime.now(timezone.utc)
        self._domain_events: List[any] = []

    @property
    def name(self) -> str:
        return self._name

    @property
    def email(self) -> Optional[EmailAddress]:
        return self._email

    @property
    def phone(self) -> Optional[PhoneNumber]:
        return self._phone

    @property
    def properties(self) -> List[Property]:
        return list(self._properties)

    @property
    def preferences(self) -> CommunicationPreferences:
        return self._preferences

    @property
    def health_score(self) -> Optional[HealthScore]:
        return self._health_score

    @property
    def domain_events(self) -> List[any]:
        return list(self._domain_events)

    def clear_domain_events(self) -> None:
        self._domain_events.clear()

    def update_name(self, name: str) -> None:
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("Customer name cannot be empty.")
        self._name = name.strip()

    def update_preferences(self, new_preferences: CommunicationPreferences) -> CustomerPreferencesUpdatedEvent:
        self._preferences = new_preferences
        event = CustomerPreferencesUpdatedEvent(
            customer_id=self.id,
            tenant_id=self.tenant_id,
            preferences=new_preferences
        )
        self._domain_events.append(event)
        return event

    def add_property(self, property: Property) -> None:
        if any(p.id == property.id for p in self._properties):
            raise ValueError(f"Property {property.id} is already linked to Customer {self.id}.")
        self._properties.append(property)

    def assign_health_score(self, score: HealthScore) -> None:
        self._health_score = score
