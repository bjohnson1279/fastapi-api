from typing import Optional
from app.domain.crm.health_score import HealthScore


class CustomerHealthScoreCalculator:
    @staticmethod
    def calculate(
        unpaid_invoices_count: int,
        has_active_contract: bool,
        has_recent_contact: bool,
        months_since_last_job: Optional[float]
    ) -> HealthScore:
        score = 100
        factors = {}

        # 1. Unpaid invoices penalty (max 45 points)
        if unpaid_invoices_count > 0:
            deduction = min(unpaid_invoices_count * 15, 45)
            score -= deduction
            factors["unpaidInvoices"] = {"count": unpaid_invoices_count, "deduction": deduction}

        # 2. Active contract retention
        if not has_active_contract:
            score -= 20
            factors["activeContract"] = {"hasContract": False, "deduction": 20}
        else:
            factors["activeContract"] = {"hasContract": True, "bonus": 0}

        # 3. Service visit recency
        if months_since_last_job is not None:
            if months_since_last_job > 12:
                score -= 30
                factors["serviceInactivity"] = {"months": round(months_since_last_job), "deduction": 30}
            elif months_since_last_job > 6:
                score -= 15
                factors["serviceInactivity"] = {"months": round(months_since_last_job), "deduction": 15}
        else:
            score -= 10
            factors["serviceInactivity"] = {"reason": "no_completed_service_visits", "deduction": 10}

        # 4. Communication engagement bonus
        if has_recent_contact:
            score = min(100, score + 10)
            factors["recentContact"] = {"withinDays": 30, "bonus": 10}

        return HealthScore(score, factors)
