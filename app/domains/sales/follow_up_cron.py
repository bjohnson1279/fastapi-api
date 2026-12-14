from datetime import datetime
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.domains.comms.notification_service import NotificationService
from app.domains.comms.consent_service import channel_allowed
from app.models.all_models import AutomatedFollowup, CustomerEmail, Customer, Campaign


async def process_automated_followups():
    print("Running automated follow-ups cron...")
    now = datetime.utcnow()
    svc = NotificationService()
    sent = 0
    failed = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(AutomatedFollowup).where(
                AutomatedFollowup.sent_status == "pending",
                AutomatedFollowup.scheduled_date <= now,
            ).limit(50)
        )
        pending = result.scalars().all()

        for followup in pending:
            try:
                # Follow-ups are marketing email: honor the customer's email opt-out (CAN-SPAM).
                if not await channel_allowed(db, followup.customer_id, "EMAIL"):
                    followup.sent_status = "skipped"
                    await db.commit()
                    continue

                em_res = await db.execute(
                    select(CustomerEmail).where(
                        CustomerEmail.customer_id == followup.customer_id,
                        CustomerEmail.is_primary == True,
                    )
                )
                email_row = em_res.scalars().first()
                if email_row and getattr(email_row, "email_address", None):
                    cust_name = getattr(getattr(followup, "customer", None), "name", "Valued Customer")
                    camp_name = getattr(getattr(followup, "campaign", None), "name", "Servicing Team")
                    svc.send_email(
                        email_row.email_address,
                        f"Follow up from {camp_name}",
                        f"Hello {cust_name},\n\nWe wanted to follow up regarding your recent service.\n\nBest regards,\nYour Servicing Team",
                        customer_id=followup.customer_id,
                    )
                    followup.sent_status = "sent"
                    sent += 1
                else:
                    followup.sent_status = "failed"
                    failed += 1
            except Exception as exc:
                print(f"Failed to process follow-up {getattr(followup, 'id', 'unknown')}: {exc}")
                followup.sent_status = "failed"
                failed += 1
            await db.commit()

    return {"processed": len(pending), "sent": sent, "failed": failed}
