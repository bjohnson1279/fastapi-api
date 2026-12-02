from abc import ABC, abstractmethod
from typing import List, Optional
from app.domain.sales.service_agreement import ServiceAgreement
from app.domain.sales.territory import Territory
from app.domain.sales.sales_campaign import SalesCampaign


class IServiceAgreementRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[ServiceAgreement]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[ServiceAgreement]:
        pass

    @abstractmethod
    async def save(self, agreement: ServiceAgreement) -> None:
        pass


class ITerritoryRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Territory]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None) -> List[Territory]:
        pass

    @abstractmethod
    async def save(self, territory: Territory) -> None:
        pass


class ICampaignRepository(ABC):
    @abstractmethod
    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[SalesCampaign]:
        pass

    @abstractmethod
    async def find_all(self, tenant_id: Optional[str] = None) -> List[SalesCampaign]:
        pass

    @abstractmethod
    async def save(self, campaign: SalesCampaign) -> None:
        pass
