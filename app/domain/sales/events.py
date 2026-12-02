from datetime import datetime, timezone
from typing import Optional
from app.domain.billing.money import Money


class AgreementSignedEvent:
    def __init__(
        self,
        agreement_id: str,
        tenant_id: str,
        customer_id: str,
        property_id: str,
        recurring_amount: Money,
        cadence: str,
        start_date: datetime,
        signed_at: datetime,
        occurred_at: Optional[datetime] = None
    ):
        self.agreement_id = agreement_id
        self.tenant_id = tenant_id
        self.customer_id = customer_id
        self.property_id = property_id
        self.recurring_amount = recurring_amount
        self.cadence = cadence
        self.start_date = start_date
        self.signed_at = signed_at
        self.occurred_at = occurred_at or datetime.now(timezone.utc)


class AgreementCancelledEvent:
    def __init__(
        self,
        agreement_id: str,
        tenant_id: str,
        reason: Optional[str] = None,
        occurred_at: Optional[datetime] = None
    ):
        self.agreement_id = agreement_id
        self.tenant_id = tenant_id
        self.reason = reason
        self.occurred_at = occurred_at or datetime.now(timezone.utc)
