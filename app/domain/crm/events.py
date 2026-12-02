from dataclasses import dataclass, field
from datetime import datetime, timezone
from app.domain.crm.communication_preferences import CommunicationPreferences


@dataclass(frozen=True)
class CustomerPreferencesUpdatedEvent:
    customer_id: str
    tenant_id: str
    preferences: CommunicationPreferences
    occurred_on: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
