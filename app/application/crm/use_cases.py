from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.health_calculator import CustomerHealthScoreCalculator
from app.infrastructure.crm.sqlalchemy_customer_repository import SqlAlchemyCustomerRepository


class GetCustomerListUseCase:
    def __init__(self, db: Session):
        self.repo = SqlAlchemyCustomerRepository(db)

    async def execute(self, tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
        customers = await self.repo.find_all(tenant_id)
        return [
            {
                "id": c.id,
                "name": c.name,
                "email": c.email.value if c.email else None,
                "propertyCount": len(c.properties),
                "properties": [
                    {
                        "id": p.id,
                        "address": p.address.street,
                        "city": p.address.city,
                        "state": p.address.state,
                        "zipCode": p.address.zip_code,
                    }
                    for p in c.properties
                ],
                "createdAt": str(c.created_at) if c.created_at else None,
            }
            for c in customers
        ]


class GetCustomerProfileUseCase:
    def __init__(self, db: Session):
        self.repo = SqlAlchemyCustomerRepository(db)

    async def execute(self, customer_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        customer = await self.repo.find_by_id(customer_id, tenant_id)
        if not customer:
            return None

        prefs = customer.preferences
        return {
            "id": customer.id,
            "tenantId": customer.tenant_id,
            "name": customer.name,
            "email": customer.email.value if customer.email else None,
            "phone": customer.phone.value if customer.phone else None,
            "properties": [
                {
                    "id": p.id,
                    "address": p.address.street,
                    "city": p.address.city,
                    "state": p.address.state,
                    "zipCode": p.address.zip_code,
                    "fullAddress": p.address.full_address,
                }
                for p in customer.properties
            ],
            "preferences": {
                "smsEnabled": prefs.sms_enabled,
                "emailEnabled": prefs.email_enabled,
                "voiceEnabled": prefs.voice_enabled,
                "pushEnabled": prefs.push_enabled,
                "optOutTimestamp": str(prefs.opt_out_timestamp) if prefs.opt_out_timestamp else None,
            },
            "healthScore": {
                "score": customer.health_score.score,
                "riskLevel": customer.health_score.risk_level,
                "factors": customer.health_score.factors,
                "calculatedAt": str(customer.health_score.calculated_at),
            } if customer.health_score else None,
            "createdAt": str(customer.created_at) if customer.created_at else None,
        }


class UpdateCustomerPreferencesUseCase:
    def __init__(self, db: Session):
        self.repo = SqlAlchemyCustomerRepository(db)

    async def execute(self, customer_id: str, tenant_id: Optional[str], data: Dict[str, Any]) -> Dict[str, Any]:
        customer = await self.repo.find_by_id(customer_id, tenant_id)
        if not customer:
            raise ValueError(f"Customer with ID '{customer_id}' not found.")

        current_prefs = customer.preferences
        new_prefs = current_prefs.with_updated_channels(
            sms=data.get("smsEnabled"),
            email=data.get("emailEnabled"),
            voice=data.get("voiceEnabled"),
            push=data.get("pushEnabled"),
        )

        event = customer.updatePreferences(new_prefs) if hasattr(customer, 'updatePreferences') else customer.update_preferences(new_prefs)
        await self.repo.save(customer)

        return {
            "customerId": customer.id,
            "smsEnabled": customer.preferences.sms_enabled,
            "emailEnabled": customer.preferences.email_enabled,
            "voiceEnabled": customer.preferences.voice_enabled,
            "pushEnabled": customer.preferences.push_enabled,
            "optOutTimestamp": str(customer.preferences.opt_out_timestamp) if customer.preferences.opt_out_timestamp else None,
        }


class CalculateCustomerHealthScoreUseCase:
    def __init__(self, db: Session):
        self.repo = SqlAlchemyCustomerRepository(db)

    async def execute(
        self,
        customer_id: str,
        tenant_id: Optional[str],
        unpaid_invoices_count: int,
        has_active_contract: bool,
        has_recent_contact: bool,
        months_since_last_job: Optional[float]
    ) -> Dict[str, Any]:
        customer = await self.repo.find_by_id(customer_id, tenant_id)
        if not customer:
            raise ValueError(f"Customer with ID '{customer_id}' not found.")

        score = CustomerHealthScoreCalculator.calculate(
            unpaid_invoices_count=unpaid_invoices_count,
            has_active_contract=has_active_contract,
            has_recent_contact=has_recent_contact,
            months_since_last_job=months_since_last_job,
        )

        customer.assign_health_score(score)
        await self.repo.save(customer)

        return {
            "customerId": customer.id,
            "score": score.score,
            "riskLevel": score.risk_level,
            "factors": score.factors,
            "calculatedAt": str(score.calculated_at),
        }
