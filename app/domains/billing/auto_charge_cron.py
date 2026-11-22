import asyncio
import uuid
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.domains.billing.stripe_service import StripeService
from app.models.all_models import Invoice, Payment


async def auto_charge_recurring_contracts():
    print("Running auto-charge recurring contracts...")
    succeeded = 0
    failed = 0
    processed = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Invoice).where(Invoice.status == "unpaid").limit(50))
        due_invoices = result.scalars().all()
        processed = len(due_invoices)

        for inv in due_invoices:
            try:
                amount_dollars = float(getattr(inv, "total_amount", 0) or 0)
                amount_cents = int(round(amount_dollars * 100))
                if amount_cents <= 0:
                    continue

                intent = StripeService.create_payment_intent(amount_cents, "usd")
                txn_id = getattr(intent, "id", None) or (intent.get("id") if isinstance(intent, dict) else f"pi_auto_{inv.id}")
                customer_id = getattr(inv, "customer_id", None) or getattr(getattr(inv, "job", None), "customer_id", None)

                if customer_id:
                    payment = Payment(
                        id=uuid.uuid4(),
                        invoice_id=inv.id,
                        customer_id=customer_id,
                        amount=amount_dollars,
                        method="card",
                        status="completed",
                        external_transaction_id=txn_id,
                    )
                    db.add(payment)

                inv.status = "paid"
                await db.commit()
                succeeded += 1
            except Exception as exc:
                print(f"Auto-charge failed for invoice {getattr(inv, 'id', 'unknown')}: {exc}")
                failed += 1

    return {"processed": processed, "succeeded": succeeded, "failed": failed}


if __name__ == "__main__":
    asyncio.run(auto_charge_recurring_contracts())
