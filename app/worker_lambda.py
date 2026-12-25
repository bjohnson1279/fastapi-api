import asyncio
import os

from app.core.database import verify_database_roles, worker_job
from app.main import process_notification_queue
from app.domains.comms.pre_visit_cron import generate_pre_visit_notifications
from app.domains.crm.health_score_cron import calculate_nightly_health_scores
from app.domains.dispatch.job_generation_cron import calculate_daily_job_generation
from app.domains.billing.auto_charge_cron import auto_charge_recurring_contracts
from app.domains.dispatch.inventory_cron import process_low_stock_inventory
from app.domains.sales.follow_up_cron import process_automated_followups

WORKER_JOBS = {
    "notifications": process_notification_queue,
    "pre_visit_notifications": generate_pre_visit_notifications,
    "health_scores": calculate_nightly_health_scores,
    "job_generation": calculate_daily_job_generation,
    "auto_charge": auto_charge_recurring_contracts,
    "inventory_low_stock": process_low_stock_inventory,
    "automated_followups": process_automated_followups,
}

_roles_verified = False


async def _dispatch(event: dict):
    global _roles_verified
    os.environ.setdefault("RUNTIME_MODE", "lambda")
    os.environ.setdefault("ENABLE_BACKGROUND_JOBS", "true")
    if not _roles_verified:
        await verify_database_roles()
        _roles_verified = True

    job_name = (event or {}).get("job") or ((event or {}).get("detail") or {}).get("job") or ""
    runner = WORKER_JOBS.get(job_name)
    if runner is None:
        raise ValueError(f'Unknown worker job "{job_name}". Expected one of: {", ".join(WORKER_JOBS.keys())}')

    result = await worker_job(runner)()
    return {"ok": True, "job": job_name, "result": result}


def handler(event, context=None):
    return asyncio.run(_dispatch(event))


def reset_worker_state_for_test():
    global _roles_verified
    _roles_verified = False
