from typing import List, Dict, Any
from app.domain.billing.money import Money
from app.domain.billing.cadence import monthly_multiplier_for_cadence


class RecurringRevenueCalculator:
    @staticmethod
    def calculate(contracts: List[Dict[str, Any]], currency: str = "USD") -> Dict[str, Any]:
        total_mrr_cents = 0

        for contract in contracts:
            cadence = contract.get("cadence", "ONE_TIME")
            recurring_amount: Money = contract.get("recurring_amount") or Money.zero(currency)
            multiplier = monthly_multiplier_for_cadence(cadence)
            total_mrr_cents += int(round(recurring_amount.amount_in_cents * multiplier))

        mrr = Money.from_cents(total_mrr_cents, currency)
        arr = mrr.multiply(12)

        return {
            "mrr": mrr,
            "arr": arr,
            "active_contracts_count": len(contracts)
        }
