from typing import Optional, Dict, Any
from app.domain.billing.money import Money


class TerritoryPerformanceCalculator:
    @staticmethod
    def calculate(
        total_pins: int,
        pitched: int,
        sold: int,
        not_home: int,
        not_interested: int,
        dnk_count: int,
        quota_target: Optional[Money] = None,
        actual_revenue: Optional[Money] = None
    ) -> Dict[str, Any]:
        t_pins = max(0, total_pins)
        t_pitched = max(0, pitched)
        t_sold = max(0, sold)
        t_not_home = max(0, not_home)
        t_not_interested = max(0, not_interested)
        t_dnk = max(0, dnk_count)

        conversion_rate = round((t_sold / t_pitched) * 100) if t_pitched > 0 else 0
        penetration_rate = round((t_sold / t_pins) * 100) if t_pins > 0 else 0

        quota_attainment_rate = 0
        if quota_target and quota_target.amount_in_cents > 0 and actual_revenue:
            quota_attainment_rate = round((actual_revenue.amount_in_cents / quota_target.amount_in_cents) * 100)

        return {
            "totalPins": t_pins,
            "pitched": t_pitched,
            "sold": t_sold,
            "notHome": t_not_home,
            "notInterested": t_not_interested,
            "dnkCount": t_dnk,
            "conversionRate": conversion_rate,
            "penetrationRate": penetration_rate,
            "quotaAttainmentRate": quota_attainment_rate
        }
