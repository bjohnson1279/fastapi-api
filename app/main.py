from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import jobs, contracts, finance, dispatch, customers, technicians, hr, canvass, analytics, webhooks, agreements, events, properties, marketing, inventory
from app.core.config import settings
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.core.database import AsyncSessionLocal
from sqlalchemy import select, update
from datetime import datetime
from app.cron.health_score import calculate_nightly_health_scores
from app.cron.job_generation import calculate_daily_job_generation

async def process_notification_queue():
    """Background task that processes pending notifications every minute."""
    from app.models.all_models import NotificationQueue
    from app.services.notification_service import NotificationService

    svc = NotificationService()
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(NotificationQueue).where(
                NotificationQueue.status == 'pending',
                NotificationQueue.scheduled_for <= datetime.utcnow()
            ).limit(50)
        )
        pending = result.scalars().all()

        for notification in pending:
            notification.status = 'processing'
            await db.commit()

            try:
                if notification.channel == 'SMS':
                    svc.send_sms(notification.contact_target, notification.message_content)
                elif notification.channel == 'VOICE':
                    svc.send_robocall(notification.contact_target, notification.message_content)
                elif notification.channel == 'EMAIL':
                    svc.send_email(notification.contact_target, 'Servicing CRM Update', notification.message_content)

                notification.status = 'completed'
                notification.processed_at = datetime.utcnow()
            except Exception as e:
                notification.status = 'failed'
                notification.error_log = str(e)
                notification.processed_at = datetime.utcnow()

            await db.commit()


scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.add_job(process_notification_queue, 'interval', minutes=1, id='notification_processor')
    scheduler.add_job(calculate_nightly_health_scores, 'cron', hour=0, minute=0, id='health_score_processor')
    scheduler.add_job(calculate_daily_job_generation, 'cron', hour=0, minute=0, id='job_generation_processor')
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "fastapi-api"}


# Core routes
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(contracts.router, prefix="/api/v1/contracts", tags=["contracts"])
app.include_router(customers.router, prefix="/api/v1/customers", tags=["customers"])
app.include_router(technicians.router, prefix="/api/v1/technicians", tags=["technicians"])
app.include_router(agreements.router, prefix="/api/v1", tags=["agreements"])
app.include_router(properties.router, prefix="/api/v1/properties", tags=["properties"])

# Finance & Analytics
app.include_router(finance.router, prefix="/api/v1", tags=["finance"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"])

# HR & Onboarding
app.include_router(hr.router, prefix="/api/v1/hr", tags=["hr"])

# Sales
app.include_router(canvass.router, prefix="/api/v1/sales", tags=["sales"])

# Dispatch
app.include_router(dispatch.router, prefix="/api/v1", tags=["dispatch"])

# Marketing
app.include_router(marketing.router, prefix="/api/v1/marketing", tags=["marketing"])

# Inventory
app.include_router(inventory.router, prefix="/api/v1/inventory", tags=["inventory"])

# Webhooks
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["webhooks"])

# SSE Events
app.include_router(events.router, prefix="/api/events", tags=["events"])
