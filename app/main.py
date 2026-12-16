import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.core.database import AsyncSessionLocal, worker_job, verify_database_roles, DatabaseContextMiddleware
from sqlalchemy import select, update
from datetime import datetime

# Domain routers
from app.domains.dispatch import routes_jobs as jobs
from app.domains.dispatch import routes_technicians as technicians
from app.domains.dispatch import routes_dispatch as dispatch
from app.domains.dispatch import routes_inventory as inventory
from app.domains.dispatch.job_generation_cron import calculate_daily_job_generation

from app.domains.billing import routes as finance
from app.domains.billing import routes_stripe_webhook as webhooks_stripe

from app.domains.crm import routes_customers as customers
from app.domains.crm.routes_surveys import router as survey_router
from app.domains.crm.routes_booking import router as booking_router
from app.domains.crm import routes_contracts as contracts
from app.domains.crm import routes_callbacks as callbacks
from app.domains.crm import routes_inspections as inspections
from app.domains.crm import routes_devices as devices
from app.domains.crm import routes_recurring as recurring
from app.domains.crm import routes_profitability as profitability
from app.domains.crm import routes_commercial as commercial
from app.domains.crm import routes_catalog as catalog
from app.domains.crm import routes_playbooks as playbooks
from app.domains.crm import routes_safety as safety
from app.domains.crm import routes_inventory_scan as inventory_scan
from app.domains.crm import routes_pricing as pricing
from app.domains.crm import routes_phase9 as phase9
from app.domains.crm import routes_properties as properties
from app.domains.crm.health_score_cron import calculate_nightly_health_scores

from app.domains.comms import routes_webhooks as webhooks
from app.domains.comms import routes_events as events
from app.domains.comms import routes_chat as chat

from app.domains.sales import routes_canvass as canvass
from app.domains.sales import routes_agreements as agreements
from app.domains.sales import routes_marketing as marketing
from app.domains.sales import routes_territories as territories

from app.domains.hr import routes as hr

from app.domains.analytics import routes as analytics


def is_within_quiet_hours(start, end, now=None) -> bool:
    if not start or not end:
        return False
    now = now or datetime.utcnow()
    def _to_mins(val):
        if hasattr(val, "hour") and hasattr(val, "minute"):
            return val.hour * 60 + val.minute
        parts = str(val).split(":")
        try:
            return int(parts[0]) * 60 + int(parts[1])
        except Exception:
            return None
    s, e = _to_mins(start), _to_mins(end)
    if s is None or e is None or s == e:
        return False
    cur = now.hour * 60 + now.minute
    return (s <= cur < e) if s < e else (cur >= s or cur < e)


async def process_notification_queue():
    """Background task that processes pending notifications every minute."""
    from app.models.all_models import NotificationQueue
    from app.models._generated import NotificationPreference
    from app.domains.comms.notification_service import NotificationService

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
                prefs = None
                customer_id = getattr(notification, 'customer_id', None)
                if customer_id:
                    pref_result = await db.execute(
                        select(NotificationPreference).where(
                            NotificationPreference.customer_id == customer_id
                        )
                    )
                    candidate = pref_result.scalars().first()
                    if candidate is not None and hasattr(candidate, 'sms_enabled'):
                        prefs = candidate

                if prefs is not None and is_within_quiet_hours(
                    getattr(prefs, "quiet_hours_start", None),
                    getattr(prefs, "quiet_hours_end", None),
                ):
                    notification.status = "pending"
                    await db.commit()
                    continue

                if customer_id:
                    sms_enabled = prefs.sms_enabled if prefs is not None and prefs.sms_enabled is not None else True
                    email_enabled = prefs.email_enabled if prefs is not None and prefs.email_enabled is not None else True
                    voice_enabled = prefs.voice_enabled if prefs is not None and prefs.voice_enabled is not None else False
                else:
                    sms_enabled = True
                    email_enabled = True
                    voice_enabled = True

                skipped = False
                if notification.channel == 'SMS':
                    if sms_enabled:
                        svc.send_sms(notification.contact_target, notification.message_content)
                    else:
                        skipped = True
                elif notification.channel == 'VOICE':
                    if voice_enabled:
                        svc.send_robocall(notification.contact_target, notification.message_content)
                    else:
                        skipped = True
                elif notification.channel == 'EMAIL':
                    if email_enabled:
                        svc.send_email(notification.contact_target, 'Servicing CRM Update', notification.message_content)
                    else:
                        skipped = True

                if skipped:
                    notification.status = 'skipped'
                    notification.error_log = 'Opted out'
                else:
                    notification.status = 'completed'
                notification.processed_at = datetime.utcnow()
            except Exception as e:
                notification.status = 'failed'
                notification.error_log = str(e)
                notification.processed_at = datetime.utcnow()

            await db.commit()


scheduler = AsyncIOScheduler()


from app.domains.comms.pre_visit_cron import generate_pre_visit_notifications
from app.domains.billing.auto_charge_cron import auto_charge_recurring_contracts
from app.domains.sales.follow_up_cron import process_automated_followups
from app.domains.dispatch.inventory_cron import process_low_stock_inventory

@asynccontextmanager
async def lifespan(app: FastAPI):
    await verify_database_roles()
    enabled = os.getenv('ENABLE_BACKGROUND_JOBS', 'true').lower() == 'true'
    if enabled:
        scheduler.add_job(worker_job(process_notification_queue), 'interval', minutes=1, id='notification_processor')
        scheduler.add_job(worker_job(calculate_nightly_health_scores), 'cron', hour=0, minute=0, id='health_score_processor')
        scheduler.add_job(worker_job(calculate_daily_job_generation), 'cron', hour=0, minute=0, id='job_generation_processor')
        scheduler.add_job(worker_job(generate_pre_visit_notifications), 'cron', minute=0, id='pre_visit_notification_generator')
        scheduler.add_job(worker_job(auto_charge_recurring_contracts), 'cron', hour=1, minute=0, id='auto_charge_processor')
        scheduler.add_job(worker_job(process_low_stock_inventory), 'cron', hour=6, minute=0, id='inventory_low_stock_processor')
        scheduler.add_job(worker_job(process_automated_followups), 'cron', hour=9, minute=0, id='automated_followup_processor')
        scheduler.start()
    try:
        yield
    finally:
        if enabled:
            scheduler.shutdown()



app = FastAPI(
    title=settings.PROJECT_NAME,
    description="API documentation for Servicing CRM operations (Dispatch, Finance, etc.)",
    version="1.0.0",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan
)

from app.core.rate_limiter import limiter, RateLimitExceeded, _rate_limit_exceeded_handler
from app.core.usage_metering import UsageMeteringMiddleware

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Page-Limit","X-Has-More","X-Next-Cursor"],
)

app.add_middleware(UsageMeteringMiddleware)

from app.core.audit_middleware import AuditMiddleware
app.add_middleware(AuditMiddleware)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "fastapi-api"}


# Core routes (Dispatch, CRM, Sales)
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(contracts.router, prefix="/api/v1/contracts", tags=["contracts"])
app.include_router(callbacks.router, prefix="/api/v1/callbacks", tags=["callbacks"])
app.include_router(inspections.router, prefix="/api/v1/inspections", tags=["inspections"])
app.include_router(devices.router, prefix="/api/v1/devices", tags=["devices"])
app.include_router(catalog.router, prefix="/api/v1/catalog", tags=["catalog"])
app.include_router(playbooks.router, prefix="/api/v1/playbooks", tags=["playbooks"])
app.include_router(safety.router, prefix="/api/v1/safety", tags=["safety"])
app.include_router(inventory_scan.router, prefix="/api/v1/inventory-scan", tags=["inventory-scan"])
app.include_router(pricing.router, prefix="/api/v1/pricing", tags=["pricing"])
app.include_router(phase9.fleet_router, prefix="/api/v1/fleet", tags=["fleet"])
app.include_router(phase9.triage_router, prefix="/api/v1/triage", tags=["triage"])
app.include_router(phase9.voip_router, prefix="/api/v1/voip", tags=["voip"])
app.include_router(phase9.offline_sync_router, prefix="/api/v1/offline-sync", tags=["offline-sync"])
app.include_router(recurring.router, prefix='/api/v1/recurring', tags=['recurring'])
app.include_router(profitability.router, prefix='/api/v1/profitability', tags=['profitability'])
app.include_router(commercial.router, prefix='/api/v1/commercial', tags=['commercial'])
app.include_router(customers.router, prefix="/api/v1/customers", tags=["customers"])
app.include_router(survey_router, prefix="/api/v1/surveys", tags=["surveys"])
app.include_router(booking_router, prefix="/api/v1/booking", tags=["booking"])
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
app.include_router(territories.router)

# Dispatch
app.include_router(dispatch.router, prefix="/api/v1", tags=["dispatch"])

# Marketing
app.include_router(marketing.router, prefix="/api/v1/marketing", tags=["marketing"])

# Inventory
app.include_router(inventory.router, prefix="/api/v1/inventory", tags=["inventory"])

# Webhooks
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["webhooks"])
app.include_router(webhooks_stripe.router, prefix="/api/v1/webhooks/stripe", tags=["stripe-webhooks"])

# SSE Events
app.include_router(events.router, prefix="/api/events", tags=["events"])

# Live Chat
app.include_router(chat.router, prefix="/api/v1")

from app.core.auth import AuthenticationMiddleware, router as auth_router
from app.core.routes_audit_logs import router as audit_logs_router
app.include_router(auth_router, prefix='/api/v1/auth', tags=['authentication'])
app.include_router(audit_logs_router, prefix='/api/v1/audit-logs', tags=['audit-logs'])
app.add_middleware(AuthenticationMiddleware)

app.add_middleware(DatabaseContextMiddleware)
