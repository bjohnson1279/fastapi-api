"""Feature #20: automated post-service NPS surveys and the NPS factor for churn scoring.

The rules (one survey per job, one per customer every 30 days, #19 SMS/email
opt-outs, 7-day expiry, send 1 hour after completion, promoter +10 / passive 0 /
detractor -20) live in the shared SQL functions queue_post_service_survey and
customer_nps_signal (shared/database/057_post_service_nps.sql) so all four
backends behave the same.
"""
import json
import logging
import os
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


async def queue_post_service_survey(db: AsyncSession, job_id: Any) -> Optional[str]:
    """Queues the survey for a job that was just completed.

    Never raises: a survey problem must not fail the job update. Returns the
    survey id, or None when nothing was queued (opted out, already surveyed,
    or CUSTOMER_PORTAL_URL unset).
    """
    portal_url = os.environ.get("CUSTOMER_PORTAL_URL")
    if not portal_url or not job_id:
        return None
    try:
        survey_id = (await db.execute(
            text("SELECT queue_post_service_survey(CAST(:job AS uuid), CAST(:portal AS text))"),
            {"job": str(job_id), "portal": portal_url},
        )).scalar_one_or_none()
        await db.commit()
        return str(survey_id) if survey_id else None
    except Exception:
        logger.exception("Post-service survey was not queued for job %s", job_id)
        try:
            await db.rollback()
        except Exception:
            pass
        return None


async def customer_nps_signal(db: AsyncSession, customer_id: Any) -> Optional[dict]:
    """Latest NPS answer from the last 365 days as a health-score factor, or None. Never raises.

    Runs in a savepoint so a failure (for example migration 057 not applied yet)
    cannot abort the caller's transaction.
    """
    try:
        async with db.begin_nested():
            value = (await db.execute(
                text("SELECT customer_nps_signal(CAST(:customer AS uuid))"),
                {"customer": str(customer_id)},
            )).scalar_one_or_none()
    except Exception:
        logger.exception("NPS signal unavailable for customer %s", customer_id)
        return None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, dict) or not isinstance(value.get("adjustment"), (int, float)):
        return None
    return value
