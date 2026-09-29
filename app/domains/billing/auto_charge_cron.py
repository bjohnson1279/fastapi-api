import asyncio
from app.domains.billing.stripe_service import StripeService

async def auto_charge_recurring_contracts():
    print("Running auto-charge recurring contracts...")
    # Fetch due contracts and charge
    # StripeService.charge_customer(...)
    pass

if __name__ == "__main__":
    asyncio.run(auto_charge_recurring_contracts())
