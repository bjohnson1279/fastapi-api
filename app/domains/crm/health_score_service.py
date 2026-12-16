from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.all_models import Customer, CustomerHealthScore, ServiceContract, ContactLog
from app.domains.crm.post_service_survey import customer_nps_signal

class HealthScoreService:
    async def calculate_for_all_customers(self, db: AsyncSession):
        customers_result = await db.execute(select(Customer))
        customers = customers_result.scalars().all()

        for customer in customers:
            score = 50
            factors = {}

            # Check active contracts
            contracts_result = await db.execute(
                select(ServiceContract).where(
                    ServiceContract.customer_id == customer.id,
                    ServiceContract.status == 'active'
                )
            )
            has_active_contract = len(contracts_result.scalars().all()) > 0
            if has_active_contract:
                score += 30
            factors['has_active_contract'] = has_active_contract

            # Check recent contact
            recent_contacts_result = await db.execute(
                select(ContactLog).where(
                    ContactLog.customer_id == customer.id
                ).order_by(ContactLog.chronological_timestamp.desc()).limit(1)
            )
            latest_contact = recent_contacts_result.scalars().first()
            
            has_recent_contact = False
            if latest_contact and latest_contact.chronological_timestamp:
                now = datetime.now(timezone.utc)
                contact_time = latest_contact.chronological_timestamp
                if contact_time.tzinfo is None:
                    contact_time = contact_time.replace(tzinfo=timezone.utc)
                delta = now - contact_time
                if delta.days <= 30:
                    has_recent_contact = True
            
            if has_recent_contact:
                score += 20
            factors['has_recent_contact'] = has_recent_contact

            # Customer sentiment (Feature #20): latest NPS answer in the last year
            nps = await customer_nps_signal(db, customer.id)
            if nps:
                score += nps['adjustment']
                factors['nps'] = nps

            # Bound score between 0 and 100
            score = max(0, min(100, score))

            if score < 40:
                risk_level = "High"
            elif score <= 70:
                risk_level = "Medium"
            else:
                risk_level = "Low"

            # Check if health score exists
            existing_score_result = await db.execute(
                select(CustomerHealthScore).where(CustomerHealthScore.customer_id == customer.id)
            )
            existing_score = existing_score_result.scalars().first()

            if existing_score:
                existing_score.score = score
                existing_score.risk_level = risk_level
                existing_score.factors = factors
                existing_score.calculated_at = datetime.now(timezone.utc)
            else:
                new_score = CustomerHealthScore(
                    customer_id=customer.id,
                    score=score,
                    risk_level=risk_level,
                    factors=factors,
                    calculated_at=datetime.now(timezone.utc)
                )
                db.add(new_score)
            
        await db.commit()
