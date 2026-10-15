"""Read every mapped table, then test storage types in a rolled-back transaction."""
import asyncio
import uuid
from decimal import Decimal
from sqlalchemy import select
from app.core.database import AsyncSessionLocal, Base
from app.models.all_models import Tenant, User, UserRole, Customer, Property

async def main():
    async with AsyncSessionLocal() as session:
        try:
            for mapper in Base.registry.mappers:
                await session.execute(select(mapper.class_).limit(1))
            tenant = Tenant(name='Schema rollback fixture', business_hours={'test': True})
            session.add(tenant); await session.flush()
            user = User(tenant_id=tenant.id, email=str(uuid.uuid4())+'@schema.invalid', password_hash='schema-test-placeholder', role=UserRole.MANAGER)
            session.add(user); await session.flush()
            customer = Customer(user_id=user.id, name='Schema fixture')
            session.add_all([customer, Customer(user_id=user.id, name='Second SQL profile')]); await session.flush()
            property = Property(customer_id=customer.id, address='Schema fixture', lat=Decimal('12.3456789'), lng=Decimal('-45.1234567'))
            session.add(property); await session.flush(); await session.refresh(property)
            assert isinstance(tenant.id, uuid.UUID)
            assert tenant.business_hours == {'test': True}
            assert tenant.created_at.tzinfo is not None
            assert property.lat == Decimal('12.3456789')
            await session.refresh(user)
            assert user.role == UserRole.MANAGER
        finally:
            await session.rollback()
    print(f'PASS: {len(Base.metadata.tables)} SQLAlchemy table reads and rolled-back UUID/JSON/decimal/enum writes')

if __name__ == '__main__': asyncio.run(main())
