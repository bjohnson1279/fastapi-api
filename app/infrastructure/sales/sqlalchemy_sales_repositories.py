from typing import List, Optional
import json
from sqlalchemy.orm import Session
from app.domain.billing.money import Money
from app.domain.sales.service_agreement import ServiceAgreement
from app.domain.sales.territory import Territory
from app.domain.sales.territory_polygon import TerritoryPolygon
from app.domain.sales.agreement_signature import AgreementSignature
from app.domain.sales.repositories import IServiceAgreementRepository, ITerritoryRepository
from app.models.all_models import ServiceAgreement as DbAgreement, Territory as DbTerritory


class SqlAlchemyServiceAgreementRepository(IServiceAgreementRepository):
    def __init__(self, db: Session):
        self.db = db

    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[ServiceAgreement]:
        query = self.db.query(DbAgreement).filter(DbAgreement.id == id)
        if tenant_id:
            query = query.filter(DbAgreement.tenant_id == tenant_id)
        row = query.first()
        if not row:
            return None
        return self._map_to_domain(row)

    async def find_all(self, tenant_id: Optional[str] = None, customer_id: Optional[str] = None) -> List[ServiceAgreement]:
        query = self.db.query(DbAgreement)
        if tenant_id:
            query = query.filter(DbAgreement.tenant_id == tenant_id)
        if customer_id:
            query = query.filter(DbAgreement.customer_id == customer_id)
        rows = query.order_by(DbAgreement.created_at.desc()).all()
        return [self._map_to_domain(r) for r in rows]

    async def save(self, agreement: ServiceAgreement) -> None:
        db_agree = self.db.query(DbAgreement).filter(DbAgreement.id == agreement.id).first()
        sig_data = None
        if agreement.signature:
            sig_data = {
                "signatureSvg": agreement.signature.signature_svg,
                "name": agreement.signature.signer_name,
                "signedAt": str(agreement.signature.signed_at)
            }

        if db_agree:
            db_agree.status = agreement.status
            if hasattr(db_agree, 'signature_data'):
                db_agree.signature_data = sig_data
            if hasattr(db_agree, 'signature_svg'):
                db_agree.signature_svg = agreement.signature.signature_svg if agreement.signature else None
            db_agree.signed_at = agreement.signature.signed_at if agreement.signature else None
            if hasattr(db_agree, 'pdf_path'):
                db_agree.pdf_path = agreement.pdf_url
            if hasattr(db_agree, 'pdf_url'):
                db_agree.pdf_url = agreement.pdf_url
            db_agree.recurring_amount = agreement.recurring_amount.to_dollars()
        else:
            kwargs = dict(
                id=agreement.id,
                tenant_id=agreement.tenant_id,
                customer_id=agreement.customer_id,
                property_id=agreement.property_id,
                cadence=agreement.cadence,
                start_date=agreement.start_date,
                recurring_amount=agreement.recurring_amount.to_dollars(),
                status=agreement.status,
                signed_at=agreement.signature.signed_at if agreement.signature else None,
            )
            if hasattr(DbAgreement, 'signature_svg'):
                kwargs['signature_svg'] = agreement.signature.signature_svg if agreement.signature else None
            elif hasattr(DbAgreement, 'signature_data'):
                kwargs['signature_data'] = sig_data
            if hasattr(DbAgreement, 'pdf_url'):
                kwargs['pdf_url'] = agreement.pdf_url
            elif hasattr(DbAgreement, 'pdf_path'):
                kwargs['pdf_path'] = agreement.pdf_url
            db_agree = DbAgreement(**kwargs)
            self.db.add(db_agree)
        self.db.commit()

    def _map_to_domain(self, row: DbAgreement) -> ServiceAgreement:
        sig = None
        sig_raw = getattr(row, 'signature_data', None)
        sig_svg = getattr(row, 'signature_svg', None)
        if sig_raw and isinstance(sig_raw, dict):
            sig = AgreementSignature(
                signature_svg=sig_raw.get('signatureSvg', sig_raw.get('data', '')),
                signer_name=sig_raw.get('name'),
                signed_at=row.signed_at
            )
        elif sig_svg:
            sig = AgreementSignature(signature_svg=sig_svg, signed_at=row.signed_at)

        return ServiceAgreement(
            id=str(row.id),
            tenant_id=str(row.tenant_id),
            customer_id=str(row.customer_id),
            property_id=str(row.property_id),
            cadence=str(row.cadence),
            recurring_amount=Money.from_dollars(float(row.recurring_amount or 0)),
            start_date=row.start_date,
            status=str(row.status or "draft").lower(),
            signature=sig,
            pdf_url=getattr(row, 'pdf_url', None) or getattr(row, 'pdf_path', None),
            contract_id=str(getattr(row, 'contract_id', None)) if getattr(row, 'contract_id', None) else None,
            created_at=row.created_at
        )


class SqlAlchemyTerritoryRepository(ITerritoryRepository):
    def __init__(self, db: Session):
        self.db = db

    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Territory]:
        query = self.db.query(DbTerritory).filter(DbTerritory.id == id)
        if tenant_id:
            query = query.filter(DbTerritory.tenant_id == tenant_id)
        row = query.first()
        if not row:
            return None
        return self._map_to_domain(row)

    async def find_all(self, tenant_id: Optional[str] = None) -> List[Territory]:
        query = self.db.query(DbTerritory)
        if tenant_id:
            query = query.filter(DbTerritory.tenant_id == tenant_id)
        rows = query.order_by(DbTerritory.created_at.desc()).all()
        return [self._map_to_domain(r) for r in rows]

    async def save(self, territory: Territory) -> None:
        db_terr = self.db.query(DbTerritory).filter(DbTerritory.id == territory.id).first()
        coords_json = [c.toJSON() if hasattr(c, 'toJSON') else {'lat': c.lat, 'lng': c.lng} for c in territory.polygon.coordinates]

        if db_terr:
            db_terr.name = territory.name
            db_terr.description = territory.description
            db_terr.assigned_rep_id = territory.assigned_rep_id
            db_terr.color = territory.color
            db_terr.polygon_coordinates = coords_json
            db_terr.quota_target = territory.quota_target.to_dollars()
            db_terr.is_active = territory.is_active
        else:
            db_terr = DbTerritory(
                id=territory.id,
                tenant_id=territory.tenant_id,
                name=territory.name,
                description=territory.description,
                assigned_rep_id=territory.assigned_rep_id,
                color=territory.color,
                polygon_coordinates=coords_json,
                quota_target=territory.quota_target.to_dollars(),
                is_active=territory.is_active
            )
            self.db.add(db_terr)
        self.db.commit()

    def _map_to_domain(self, row: DbTerritory) -> Territory:
        raw_coords = row.polygon_coordinates
        if isinstance(raw_coords, str):
            try:
                raw_coords = json.loads(raw_coords)
            except Exception:
                raw_coords = []
        polygon = TerritoryPolygon(raw_coords or [(0, 0), (0, 1), (1, 1)])

        return Territory(
            id=str(row.id),
            tenant_id=str(row.tenant_id),
            name=row.name,
            polygon=polygon,
            description=row.description,
            assigned_rep_id=str(row.assigned_rep_id) if row.assigned_rep_id else None,
            color=row.color,
            quota_target=Money.from_dollars(float(row.quota_target or 0)),
            is_active=row.is_active if row.is_active is not None else True,
            created_at=row.created_at
        )
