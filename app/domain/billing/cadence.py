from enum import Enum


class BillingCadence(str, Enum):
    ONE_TIME = "ONE_TIME"
    MONTHLY = "MONTHLY"
    BI_MONTHLY = "BI_MONTHLY"
    QUARTERLY = "QUARTERLY"
    SEMI_ANNUALLY = "SEMI_ANNUALLY"
    ANNUALLY = "ANNUALLY"


def monthly_multiplier_for_cadence(cadence: BillingCadence | str) -> float:
    if isinstance(cadence, BillingCadence):
        c = cadence.value
    else:
        c = str(cadence).upper()
    if c == "MONTHLY":
        return 1.0
    elif c == "BI_MONTHLY":
        return 0.5
    elif c == "QUARTERLY":
        return 1.0 / 3.0
    elif c == "SEMI_ANNUALLY":
        return 1.0 / 6.0
    elif c == "ANNUALLY":
        return 1.0 / 12.0
    return 0.0
