from dataclasses import dataclass, field
from datetime import datetime, timezone
from app.domain.billing.money import Money


@dataclass(frozen=True)
class QuoteAcceptedEvent:
    quote_id: str
    tenant_id: str
    customer_id: str
    property_id: str
    total_amount: Money
    occurred_on: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class InvoicePaidEvent:
    invoice_id: str
    tenant_id: str
    customer_id: str
    job_id: str
    total_amount: Money
    occurred_on: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
