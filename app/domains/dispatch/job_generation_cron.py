import logging
from datetime import datetime, timedelta
from sqlalchemy import select, and_
from sqlalchemy.orm import selectinload
from app.core.database import AsyncSessionLocal
from app.models.all_models import ServiceContract, Job, NotificationQueue, CustomerEmail, Customer

logger = logging.getLogger(__name__)

async def calculate_daily_job_generation():
    """Background task that runs daily to generate jobs for active contracts."""
    logger.info("Running daily job generation cron...")
    now = datetime.utcnow()
    horizon = now + timedelta(days=30)
    
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(ServiceContract)
            .where(ServiceContract.status == 'active')
            .options(selectinload(ServiceContract.customer))
        )
        active_contracts = result.scalars().all()
        
        for contract in active_contracts:
            next_service_date = contract.start_date
            
            # Simplified cadence calculation
            while next_service_date < now.date():
                if contract.cadence == 'MONTHLY':
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=30)).date()
                elif contract.cadence == 'BI_MONTHLY':
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=60)).date()
                elif contract.cadence == 'QUARTERLY':
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=90)).date()
                elif contract.cadence == 'SEMI_ANNUALLY':
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=180)).date()
                elif contract.cadence == 'ANNUALLY':
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=365)).date()
                else:
                    next_service_date = (datetime(next_service_date.year, next_service_date.month, next_service_date.day) + timedelta(days=36500)).date() # Never
                    
            if next_service_date <= horizon.date():
                start_of_day = datetime.combine(next_service_date, datetime.min.time())
                end_of_day = datetime.combine(next_service_date, datetime.max.time())
                
                job_result = await db.execute(
                    select(Job).where(
                        and_(
                            Job.contract_id == contract.id,
                            Job.scheduled_start >= start_of_day,
                            Job.scheduled_start <= end_of_day
                        )
                    )
                )
                existing_job = job_result.scalars().first()
                
                if not existing_job:
                    new_job = Job(
                        tenant_id=contract.tenant_id,
                        customer_id=contract.customer_id,
                        property_id=contract.property_id,
                        contract_id=contract.id,
                        status='scheduled',
                        scheduled_start=start_of_day
                    )
                    db.add(new_job)
                    await db.flush() # To get new_job.id
                    
                    email_result = await db.execute(
                        select(CustomerEmail).where(
                            and_(
                                CustomerEmail.customer_id == contract.customer_id,
                                CustomerEmail.is_primary == True
                            )
                        )
                    )
                    primary_email = email_result.scalars().first()
                    contact_target = primary_email.email_address if primary_email else contract.customer.name
                    
                    new_notification = NotificationQueue(
                        tenant_id=contract.tenant_id,
                        customer_id=contract.customer_id,
                        job_id=new_job.id,
                        channel='EMAIL',
                        contact_target=contact_target,
                        message_content=f'A new service job has been scheduled for {start_of_day.strftime("%Y-%m-%d")}',
                        status='pending',
                        scheduled_for=now
                    )
                    db.add(new_notification)
                    logger.info(f"Generated job {new_job.id} for contract {contract.id}")
                    
        await db.commit()
