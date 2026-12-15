"""Feature #24: 48-hour and same-day visit reminders and service completed notices.

The rules (tenant switches, #19 opt-outs, quiet hours, once per visit) live in the
shared queue_visit_reminders() SQL from migration 059, which all four backends call.
"""
from sqlalchemy import text
from app.core.database import AsyncSessionLocal


async def generate_pre_visit_notifications():
    """Run the shared reminder sweep. Scheduled every 15 minutes."""
    try:
        async with AsyncSessionLocal() as db:
            queued = (await db.execute(text("SELECT queue_visit_reminders()"))).scalar_one()
            await db.commit()
            print(f"Visit reminders queued: {queued}")
            return queued
    except Exception as e:
        print(f"Error queueing visit reminders: {e}")
        return None
