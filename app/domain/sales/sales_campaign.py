from datetime import datetime, timezone
from typing import Optional
from app.domain.billing.money import Money


class SalesCampaign:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        name: str,
        budget: Optional[Money] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        status: str = "draft",
        created_at: Optional[datetime] = None
    ):
        if not id:
            raise ValueError("Campaign ID cannot be empty.")
        if not tenant_id:
            raise ValueError("Tenant ID cannot be empty.")
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("Campaign name cannot be empty.")

        if start_date and end_date and end_date < start_date:
            raise ValueError(f"Campaign end date ({end_date}) cannot precede start date ({start_date}).")

        self.id = id
        self.tenant_id = tenant_id
        self._name = name.strip()
        self._budget = budget
        self._start_date = start_date
        self._end_date = end_date
        self._status = status
        self.created_at = created_at or datetime.now(timezone.utc)

    @property
    def name(self) -> str:
        return self._name

    @property
    def budget(self) -> Optional[Money]:
        return self._budget

    @property
    def start_date(self) -> Optional[datetime]:
        return self._start_date

    @property
    def end_date(self) -> Optional[datetime]:
        return self._end_date

    @property
    def status(self) -> str:
        return self._status

    def activate(self) -> None:
        self._status = "active"

    def pause(self) -> None:
        self._status = "paused"

    def complete(self) -> None:
        self._status = "completed"

    def update_budget(self, budget: Optional[Money]) -> None:
        self._budget = budget
