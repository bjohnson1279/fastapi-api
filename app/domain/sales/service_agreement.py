from datetime import datetime, timezone
from typing import Optional, List, Any
from app.domain.billing.money import Money
from app.domain.sales.agreement_signature import AgreementSignature
from app.domain.sales.events import AgreementSignedEvent, AgreementCancelledEvent


class ServiceAgreement:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        customer_id: str,
        property_id: str,
        cadence: str,
        recurring_amount: Money,
        start_date: datetime,
        status: str = "draft",
        signature: Optional[AgreementSignature] = None,
        pdf_url: Optional[str] = None,
        contract_id: Optional[str] = None,
        created_at: Optional[datetime] = None
    ):
        if not id:
            raise ValueError("Agreement ID cannot be empty.")
        if not tenant_id:
            raise ValueError("Tenant ID cannot be empty.")
        if not customer_id:
            raise ValueError("Customer ID cannot be empty.")
        if not property_id:
            raise ValueError("Property ID cannot be empty.")
        if not cadence:
            raise ValueError("Cadence cannot be empty.")

        self.id = id
        self.tenant_id = tenant_id
        self.customer_id = customer_id
        self.property_id = property_id
        self.cadence = cadence
        self.recurring_amount = recurring_amount
        self.start_date = start_date
        self._status = status
        self._signature = signature
        self._pdf_url = pdf_url
        self._contract_id = contract_id
        self.created_at = created_at or datetime.now(timezone.utc)
        self._domain_events: List[Any] = []

    @property
    def status(self) -> str:
        return self._status

    @property
    def signature(self) -> Optional[AgreementSignature]:
        return self._signature

    @property
    def pdf_url(self) -> Optional[str]:
        return self._pdf_url

    @property
    def contract_id(self) -> Optional[str]:
        return self._contract_id

    @property
    def domain_events(self) -> List[Any]:
        return list(self._domain_events)

    def clear_domain_events(self) -> None:
        self._domain_events.clear()

    def set_pdf_url(self, url: str) -> None:
        if not url or not url.strip():
            raise ValueError("PDF URL cannot be empty.")
        self._pdf_url = url.strip()

    def send(self) -> None:
        if self._status != "draft":
            raise ValueError(f"Cannot mark agreement as sent when status is '{self._status}'.")
        self._status = "sent"

    def sign(self, signature_svg: str, signer_name: Optional[str] = None) -> AgreementSignedEvent:
        if self._status == "signed":
            raise ValueError(f"Agreement '{self.id}' is already signed.")
        if self._status == "cancelled":
            raise ValueError(f"Cannot sign cancelled agreement '{self.id}'.")

        self._signature = AgreementSignature(signature_svg, signer_name)
        self._status = "signed"

        event = AgreementSignedEvent(
            agreement_id=self.id,
            tenant_id=self.tenant_id,
            customer_id=self.customer_id,
            property_id=self.property_id,
            recurring_amount=self.recurring_amount,
            cadence=self.cadence,
            start_date=self.start_date,
            signed_at=self._signature.signed_at
        )
        self._domain_events.append(event)
        return event

    def link_contract(self, contract_id: str) -> None:
        if not contract_id:
            raise ValueError("Contract ID cannot be empty.")
        self._contract_id = contract_id

    def cancel(self, reason: Optional[str] = None) -> AgreementCancelledEvent:
        if self._status == "cancelled":
            raise ValueError(f"Agreement '{self.id}' is already cancelled.")

        self._status = "cancelled"
        event = AgreementCancelledEvent(self.id, self.tenant_id, reason)
        self._domain_events.append(event)
        return event
