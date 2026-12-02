from datetime import datetime, timezone
from typing import Optional
from app.domain.crm.address import Address


class Property:
    def __init__(
        self,
        id: str,
        customer_id: str,
        address: Address,
        created_at: Optional[datetime] = None
    ):
        self.id = id
        self.customer_id = customer_id
        self.address = address
        self.created_at = created_at or datetime.now(timezone.utc)
