from datetime import datetime, timezone
from typing import Optional
from app.domain.billing.money import Money
from app.domain.sales.territory_polygon import TerritoryPolygon


class Territory:
    def __init__(
        self,
        id: str,
        tenant_id: str,
        name: str,
        polygon: TerritoryPolygon,
        description: Optional[str] = None,
        assigned_rep_id: Optional[str] = None,
        color: Optional[str] = None,
        quota_target: Optional[Money] = None,
        is_active: bool = True,
        created_at: Optional[datetime] = None
    ):
        if not id:
            raise ValueError("Territory ID cannot be empty.")
        if not tenant_id:
            raise ValueError("Tenant ID cannot be empty.")
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("Territory name cannot be empty.")

        self.id = id
        self.tenant_id = tenant_id
        self._name = name.strip()
        self._polygon = polygon
        self._description = description.strip() if description else None
        self._assigned_rep_id = assigned_rep_id
        self._color = color.strip() if color else "#3b82f6"
        self._quota_target = quota_target or Money.zero()
        self._is_active = is_active
        self.created_at = created_at or datetime.now(timezone.utc)

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> Optional[str]:
        return self._description

    @property
    def assigned_rep_id(self) -> Optional[str]:
        return self._assigned_rep_id

    @property
    def color(self) -> str:
        return self._color

    @property
    def polygon(self) -> TerritoryPolygon:
        return self._polygon

    @property
    def quota_target(self) -> Money:
        return self._quota_target

    @property
    def is_active(self) -> bool:
        return self._is_active

    def update_name(self, name: str) -> None:
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("Territory name cannot be empty.")
        self._name = name.strip()

    def update_description(self, desc: Optional[str]) -> None:
        self._description = desc.strip() if desc else None

    def update_polygon(self, polygon: TerritoryPolygon) -> None:
        self._polygon = polygon

    def assign_rep(self, rep_id: Optional[str]) -> None:
        self._assigned_rep_id = rep_id

    def update_color(self, color: str) -> None:
        if not color or not isinstance(color, str) or not color.strip():
            raise ValueError("Territory color cannot be empty.")
        self._color = color.strip()

    def update_quota_target(self, quota: Money) -> None:
        self._quota_target = quota

    def activate(self) -> None:
        self._is_active = True

    def deactivate(self) -> None:
        self._is_active = False
