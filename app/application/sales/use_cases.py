import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
from app.domain.billing.money import Money
from app.domain.sales.service_agreement import ServiceAgreement
from app.domain.sales.territory_calculator import TerritoryPerformanceCalculator
from app.infrastructure.sales.sqlalchemy_sales_repositories import (
    SqlAlchemyServiceAgreementRepository,
    SqlAlchemyTerritoryRepository
)
from app.models.all_models import ServiceContract, Job


class GenerateAgreementUseCase:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SqlAlchemyServiceAgreementRepository(db)

    async def execute(
        self,
        tenant_id: str,
        customer_id: str,
        property_id: str,
        cadence: str,
        recurring_amount: float,
        start_date: datetime
    ) -> ServiceAgreement:
        agreement = ServiceAgreement(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            customer_id=customer_id,
            property_id=property_id,
            cadence=cadence,
            recurring_amount=Money.from_dollars(recurring_amount),
            start_date=start_date,
            status="draft"
        )
        await self.repo.save(agreement)
        return agreement


class SignAgreementUseCase:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SqlAlchemyServiceAgreementRepository(db)

    async def execute(
        self,
        agreement_id: str,
        signature_svg: str,
        signer_name: Optional[str] = None
    ) -> Dict[str, Any]:
        agreement = await self.repo.find_by_id(agreement_id)
        if not agreement:
            raise ValueError(f"Agreement with ID '{agreement_id}' not found.")

        # Domain invariant enforced in entity
        event = agreement.sign(signature_svg, signer_name)

        # Side-effects: create contract and job
        contract = ServiceContract(
            tenant_id=agreement.tenant_id,
            customer_id=agreement.customer_id,
            property_id=agreement.property_id,
            cadence=agreement.cadence,
            start_date=agreement.start_date,
            recurring_amount=agreement.recurring_amount.to_dollars(),
            status="active"
        )
        self.db.add(contract)
        self.db.flush()

        job = Job(
            tenant_id=agreement.tenant_id,
            customer_id=agreement.customer_id,
            property_id=agreement.property_id,
            contract_id=contract.id,
            status="draft",
            scheduled_start=agreement.start_date
        )
        self.db.add(job)

        agreement.link_contract(str(contract.id))
        await self.repo.save(agreement)

        return {
            "agreementId": agreement.id,
            "contractId": str(contract.id),
            "status": agreement.status,
            "signedAt": str(agreement.signature.signed_at) if agreement.signature else None
        }


class GetTerritoriesUseCase:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SqlAlchemyTerritoryRepository(db)

    async def execute(self, tenant_id: str) -> List[Dict[str, Any]]:
        from app.models.all_models import Territory as DbTerritory, CanvassPin as DbPin, DoNotKnockRecord as DbDnk
        rows = self.db.query(DbTerritory).filter(DbTerritory.tenant_id == tenant_id).order_by(DbTerritory.created_at.desc()).all()

        results = []
        for t in rows:
            pins = self.db.query(DbPin).filter(DbPin.territory_id == t.id).all()
            dnk_count = self.db.query(DbDnk).filter(DbDnk.territory_id == t.id).count()

            total_pins = len(pins)
            pitched = sum(1 for p in pins if getattr(p.status, 'value', str(p.status)).upper() == 'PITCHED')
            sold = sum(1 for p in pins if getattr(p.status, 'value', str(p.status)).upper() == 'SOLD')
            not_home = sum(1 for p in pins if getattr(p.status, 'value', str(p.status)).upper() == 'NOT_HOME')
            not_interested = sum(1 for p in pins if getattr(p.status, 'value', str(p.status)).upper() == 'NOT_INTERESTED')
            pin_dnk = sum(1 for p in pins if getattr(p, 'is_do_not_knock', False))

            stats = TerritoryPerformanceCalculator.calculate(
                total_pins=total_pins,
                pitched=pitched,
                sold=sold,
                not_home=not_home,
                not_interested=not_interested,
                dnk_count=pin_dnk + dnk_count,
                quota_target=Money.from_dollars(float(t.quota_target or 0))
            )

            results.append({
                "id": str(t.id),
                "name": t.name,
                "description": t.description,
                "assignedRepId": str(t.assigned_rep_id) if t.assigned_rep_id else None,
                "color": t.color,
                "polygonCoordinates": t.polygon_coordinates,
                "quotaTarget": float(t.quota_target or 0),
                "isActive": t.is_active,
                "stats": stats
            })

        return results
