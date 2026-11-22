from datetime import datetime, timedelta
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.models.all_models import Job, NotificationQueue, Customer

async def generate_pre_visit_notifications():
    """Background task to generate pre-visit notifications for jobs ~48 hours away."""
    try:
        now = datetime.utcnow()
        in_48_hours = now + timedelta(hours=48)
        in_49_hours = now + timedelta(hours=49)

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Job).join(Customer, Job.customer_id == Customer.id).where(
                    Job.status == 'scheduled',
                    Job.scheduled_start >= in_48_hours,
                    Job.scheduled_start < in_49_hours
                )
            )
            upcoming_jobs = result.scalars().all()

            for job in upcoming_jobs:
                # Check for existing notification
                existing = await db.execute(
                    select(NotificationQueue).where(
                        NotificationQueue.job_id == job.id,
                        NotificationQueue.message_content.like('Reminder:%')
                    )
                )
                if not existing.scalars().first():
                    # Need customer info
                    cust_result = await db.execute(select(Customer).where(Customer.id == job.customer_id))
                    customer = cust_result.scalars().first()
                    
                    if customer:
                        contact_target = getattr(customer, 'phone', None) or getattr(customer, 'email', None) or ''
                        channel = 'SMS' if getattr(customer, 'phone', None) else 'EMAIL'
                        
                        notification = NotificationQueue(
                            tenant_id=getattr(job, 'tenant_id', None),
                            customer_id=job.customer_id,
                            job_id=job.id,
                            channel=channel,
                            contact_target=contact_target,
                            message_content=f"Reminder: You have an upcoming service appointment scheduled for {job.scheduled_start.strftime('%Y-%m-%d %H:%M:%S')}.",
                            status='pending',
                            scheduled_for=datetime.utcnow()
                        )
                        db.add(notification)
            await db.commit()
    except Exception as e:
        print(f"Error generating pre-visit notifications: {e}")
