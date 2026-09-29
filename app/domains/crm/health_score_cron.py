from app.core.database import AsyncSessionLocal
from app.domains.crm.health_score_service import HealthScoreService
import logging

logger = logging.getLogger(__name__)

async def calculate_nightly_health_scores():
    """Background task to recalculate health scores for all customers."""
    logger.info("Starting nightly health score calculation...")
    svc = HealthScoreService()
    async with AsyncSessionLocal() as db:
        try:
            await svc.calculate_for_all_customers(db)
            logger.info("Completed nightly health score calculation.")
        except Exception as e:
            logger.error(f"Error calculating health scores: {e}")
