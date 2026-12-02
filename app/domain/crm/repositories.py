from abc import ABC, abstractmethod
from typing import List, Optional
from app.domain.crm.customer import Customer


class ICustomerRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Customer]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None) -> List[Customer]:
        pass

    @abstractmethod
    async def save(self, customer: Customer) -> None:
        pass
