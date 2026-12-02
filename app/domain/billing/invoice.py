from datetime import datetime, timezone
from typing import List, Optional
from app.domain.billing.money import Money
from app.domain.billing.events import InvoicePaidEvent


class Invoice:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        customer_id: str,
        job_id: str,
        total_amount: Money,
        paid_amount: Optional[Money] = None,
        status: str = "unpaid",
        created_at: Optional[datetime] = None,
    ):
        if total_amount.amount_in_cents <= 0:
            raise ValueError(f"Invoice total amount must be positive. Received: {total_amount.amount_in_cents} cents")
        self.id = id
        self.tenant_id = tenant_id
        self.customer_id = customer_id
        self.job_id = job_id
        self.total_amount = total_amount
        self._paid_amount = paid_amount or Money.zero(total_amount.currency)
        self._status = status
        self.created_at = created_at or datetime.now(timezone.utc)
        self._domain_events: List[InvoicePaidEvent] = []

    @property
    def status(self) -> str:
        return self._status

    @property
    def paid_amount(self) -> Money:
        return self._paid_amount

    @property
    def remaining_balance(self) -> Money:
        return self.total_amount.subtract(self._paid_amount)

    @property
    def domain_events(self) -> List[InvoicePaidEvent]:
        return list(self._domain_events)

    def clear_domain_events(self) -> None:
        self._domain_events.clear()

    def apply_payment(self, payment_amount: Money) -> Optional[InvoicePaidEvent]:
        if self._status == "paid":
            raise ValueError(f"Invoice {self.id} is already fully paid.")
        if self._status == "void":
            raise ValueError(f"Cannot apply payment to voided invoice {self.id}.")
        if payment_amount.amount_in_cents <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if payment_amount.is_greater_than(self.remaining_balance):
            raise ValueError(
                f"Payment amount of ${payment_amount.to_dollars():.2f} exceeds remaining balance of ${self.remaining_balance.to_dollars():.2f}."
            )

        self._paid_amount = self._paid_amount.add(payment_amount)

        if self._paid_amount.equals(self.total_amount):
            self._status = "paid"
            event = InvoicePaidEvent(
                invoice_id=self.id,
                tenant_id=self.tenant_id,
                customer_id=self.customer_id,
                job_id=self.job_id,
                total_amount=self.total_amount,
            )
            self._domain_events.append(event)
            return event
        else:
            self._status = "partially_paid"
            return None

    def void(self) -> None:
        if self._paid_amount.amount_in_cents > 0:
            raise ValueError("Cannot void an invoice that has payments applied. Please refund payments first.")
        self._status = "void"
