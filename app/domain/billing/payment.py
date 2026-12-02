from datetime import datetime, timezone
from typing import Optional
from app.domain.billing.money import Money


class Payment:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        customer_id: str,
        amount: Money,
        method: str,
        status: str = "completed",
        invoice_id: Optional[str] = None,
        external_transaction_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
    ):
        if amount.amount_in_cents <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        self.id = id
        self.tenant_id = tenant_id
        self.customer_id = customer_id
        self.amount = amount
        self.method = method
        self.status = status
        self.invoice_id = invoice_id
        self.external_transaction_id = external_transaction_id
        self.created_at = created_at or datetime.now(timezone.utc)
