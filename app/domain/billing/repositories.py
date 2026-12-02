from abc import ABC, abstractmethod
from typing import List, Optional
from app.domain.billing.quote import Quote
from app.domain.billing.invoice import Invoice
from app.domain.billing.payment import Payment


class IQuoteRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Quote]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Quote]:
        pass

    @abstractmethod
    async def save(self, quote: Quote) -> None:
        pass


class IInvoiceRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Invoice]:
        pass

    @abstractmethod
    async def find_by_job_id(self, job_id: str, tenant_id: Optional[str] = None) -> Optional[Invoice]:
        pass

    @abstractmethod
    async def find_outstanding(self, tenant_id: Optional[str] = None) -> List[Invoice]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Invoice]:
        pass

    @abstractmethod
    async def save(self, invoice: Invoice) -> None:
        pass


class IPaymentRepository(ABC):
    @abstractmethod
    async def save(self, payment: Payment) -> None:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[Payment]:
        pass
