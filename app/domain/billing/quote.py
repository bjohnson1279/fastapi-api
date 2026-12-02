from datetime import datetime, timezone
from typing import List, Optional
from app.domain.billing.money import Money
from app.domain.billing.events import QuoteAcceptedEvent


class Quote:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        customer_id: str,
        property_id: str,
        total_amount: Money,
        status: str = "draft",
        created_at: Optional[datetime] = None,
        accepted_at: Optional[datetime] = None,
    ):
        if total_amount.amount_in_cents < 0:
            raise ValueError("Quote total amount cannot be negative.")
        self.id = id
        self.tenant_id = tenant_id
        self.customer_id = customer_id
        self.property_id = property_id
        self.total_amount = total_amount
        self._status = status
        self.created_at = created_at or datetime.now(timezone.utc)
        self.accepted_at = accepted_at
        self._domain_events: List[QuoteAcceptedEvent] = []

    @property
    def status(self) -> str:
        return self._status

    @property
    def domain_events(self) -> List[QuoteAcceptedEvent]:
        return list(self._domain_events)

    def clear_domain_events(self) -> None:
        self._domain_events.clear()

    def accept(self) -> QuoteAcceptedEvent:
        if self._status == "accepted":
            raise ValueError(f"Quote {self.id} is already accepted.")
        if self._status == "rejected":
            raise ValueError(f"Cannot accept rejected quote {self.id}.")

        self._status = "accepted"
        self.accepted_at = datetime.now(timezone.utc)

        event = QuoteAcceptedEvent(
            quote_id=self.id,
            tenant_id=self.tenant_id,
            customer_id=self.customer_id,
            property_id=self.property_id,
            total_amount=self.total_amount,
        )
        self._domain_events.append(event)
        return event

    def reject(self) -> None:
        if self._status == "accepted":
            raise ValueError(f"Cannot reject already accepted quote {self.id}.")
        self._status = "rejected"
