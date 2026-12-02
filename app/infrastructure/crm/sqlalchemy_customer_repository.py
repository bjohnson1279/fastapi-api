from typing import List, Optional
from sqlalchemy.orm import Session
from app.domain.crm.customer import Customer
from app.domain.crm.property import Property
from app.domain.crm.email_address import EmailAddress
from app.domain.crm.phone_number import PhoneNumber
from app.domain.crm.address import Address
from app.domain.crm.communication_preferences import CommunicationPreferences
from app.domain.crm.health_score import HealthScore
from app.domain.crm.repositories import ICustomerRepository
from app.models.all_models import (
    Customer as DbCustomer,
    User as DbUser,
    Property as DbProperty,
    CustomerHealthScore as DbCustomerHealthScore
)
from app.models._generated import NotificationPreference as DbNotificationPreference


class SqlAlchemyCustomerRepository(ICustomerRepository):
    def __init__(self, db: Session):
        self.db = db

    async def find_by_id(self, id: str, tenant_id: Optional[str] = None) -> Optional[Customer]:
        query = self.db.query(DbCustomer).filter(DbCustomer.id == id)
        if tenant_id:
            query = query.join(DbUser, DbCustomer.user_id == DbUser.id).filter(DbUser.tenant_id == tenant_id)
        row = query.first()
        if not row:
            return None
        return self._map_to_domain(row, tenant_id)

    async def find_all(self, tenant_id: Optional[str] = None) -> List[Customer]:
        query = self.db.query(DbCustomer)
        if tenant_id:
            query = query.join(DbUser, DbCustomer.user_id == DbUser.id).filter(DbUser.tenant_id == tenant_id)
        rows = query.order_by(DbCustomer.created_at.desc()).all()
        return [self._map_to_domain(r, tenant_id) for r in rows]

    async def save(self, customer: Customer) -> None:
        db_cust = self.db.query(DbCustomer).filter(DbCustomer.id == customer.id).first()
        if db_cust:
            db_cust.name = customer.name
        else:
            db_cust = DbCustomer(
                id=customer.id,
                name=customer.name,
                user_id=customer.user_id
            )
            self.db.add(db_cust)

        # Upsert communication preferences
        prefs = customer.preferences
        db_pref = self.db.query(DbNotificationPreference).filter(
            DbNotificationPreference.customer_id == customer.id
        ).first()

        if db_pref:
            db_pref.sms_enabled = prefs.sms_enabled
            db_pref.email_enabled = prefs.email_enabled
            db_pref.voice_enabled = prefs.voice_enabled
            db_pref.push_enabled = prefs.push_enabled
            db_pref.opt_out_timestamp = prefs.opt_out_timestamp
        else:
            db_pref = DbNotificationPreference(
                customer_id=customer.id,
                sms_enabled=prefs.sms_enabled,
                email_enabled=prefs.email_enabled,
                voice_enabled=prefs.voice_enabled,
                push_enabled=prefs.push_enabled,
                opt_out_timestamp=prefs.opt_out_timestamp
            )
            self.db.add(db_pref)

        # Save health score if updated
        if customer.health_score:
            db_hs = DbCustomerHealthScore(
                customer_id=customer.id,
                score=customer.health_score.score,
                risk_level=customer.health_score.risk_level,
                factors=customer.health_score.factors,
                calculated_at=customer.health_score.calculated_at
            )
            self.db.add(db_hs)

        self.db.commit()

    def _map_to_domain(self, row: DbCustomer, fallback_tenant_id: Optional[str] = None) -> Customer:
        tenant_id = row.user.tenant_id if row.user else (fallback_tenant_id or "")
        
        email = None
        if row.user and row.user.email:
            try:
                email = EmailAddress(row.user.email)
            except Exception:
                pass
        elif hasattr(row, 'emails') and row.emails:
            for em in row.emails:
                try:
                    email = EmailAddress(em.email_address)
                    break
                except Exception:
                    pass

        phone = None
        if hasattr(row, 'phones') and row.phones:
            for ph in row.phones:
                try:
                    phone = PhoneNumber(ph.phone_number)
                    break
                except Exception:
                    pass

        properties = []
        for p in (row.properties or []):
            try:
                addr = Address(
                    street=p.address or "",
                    city=p.city or "",
                    state=p.state or "",
                    zip_code=p.zip_code or ""
                )
                properties.append(Property(id=str(p.id), customer_id=str(row.id), address=addr))
            except Exception:
                pass

        # Preferences
        db_pref = self.db.query(DbNotificationPreference).filter(
            DbNotificationPreference.customer_id == row.id
        ).first()

        preferences = CommunicationPreferences(
            sms_enabled=db_pref.sms_enabled if db_pref and db_pref.sms_enabled is not None else True,
            email_enabled=db_pref.email_enabled if db_pref and db_pref.email_enabled is not None else True,
            voice_enabled=db_pref.voice_enabled if db_pref and db_pref.voice_enabled is not None else False,
            push_enabled=db_pref.push_enabled if db_pref and db_pref.push_enabled is not None else False,
            opt_out_timestamp=db_pref.opt_out_timestamp if db_pref else None
        )

        # Health score
        health_score = None
        db_hs = self.db.query(DbCustomerHealthScore).filter(
            DbCustomerHealthScore.customer_id == row.id
        ).order_by(DbCustomerHealthScore.calculated_at.desc()).first()

        if db_hs:
            health_score = HealthScore(
                score=int(db_hs.score),
                factors=db_hs.factors if isinstance(db_hs.factors, dict) else {},
                calculated_at=db_hs.calculated_at
            )

        return Customer(
            id=str(row.id),
            tenant_id=tenant_id,
            name=row.name,
            user_id=str(row.user_id) if row.user_id else None,
            email=email,
            phone=phone,
            properties=properties,
            preferences=preferences,
            health_score=health_score,
            created_at=row.created_at
        )
