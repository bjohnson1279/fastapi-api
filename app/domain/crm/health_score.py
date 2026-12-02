from datetime import datetime, timezone
from typing import Dict, Any, Optional


class HealthScore:
    def __init__(
        self,
        score: int,
        factors: Optional[Dict[str, Any]] = None,
        calculated_at: Optional[datetime] = None
    ):
        self.score = max(0, min(100, int(round(score))))
        self.factors = dict(factors or {})
        self.calculated_at = calculated_at or datetime.now(timezone.utc)

        if self.score < 40:
            self.risk_level = "high"
        elif self.score <= 70:
            self.risk_level = "medium"
        else:
            self.risk_level = "low"

    def is_high_risk(self) -> bool:
        return self.risk_level == "high"

    def equals(self, other: object) -> bool:
        if not isinstance(other, HealthScore):
            return False
        return self.score == other.score and self.risk_level == other.risk_level

    def __eq__(self, other: object) -> bool:
        return self.equals(other)
