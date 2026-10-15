from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List

from app.core.database import get_db
from app.models.all_models import ServiceContract, Customer, User, Property
from app.schemas.contract import ContractCreate, ContractResponse

router = APIRouter()

@router.get("/", response_model=List[ContractResponse])
async def list_contracts(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ServiceContract).where(ServiceContract.tenant_id == request.state.tenant_id))
    contracts = result.scalars().all()
    return contracts

@router.post("/", response_model=ContractResponse, status_code=201)
async def create_contract(contract_in: ContractCreate, request: Request, db: AsyncSession = Depends(get_db)):
    if request.state.user_role not in ('SUPER_ADMIN','MANAGER'):
        raise HTTPException(403, 'Insufficient permissions')
    body = contract_in.model_dump()
    tenant = request.state.tenant_id
    customer = (await db.execute(select(Customer.id).where(Customer.id == body['customer_id'], Customer.user.has(User.tenant_id == tenant)))).scalar_one_or_none()
    property_id = (await db.execute(select(Property.id).where(Property.id == body['property_id'], Property.customer_id == body['customer_id']))).scalar_one_or_none()
    if not customer or not property_id:
        raise HTTPException(404, 'Customer or property not found')
    body['tenant_id'] = tenant
    new_contract = ServiceContract(**body)
    db.add(new_contract)
    await db.commit()
    await db.refresh(new_contract)
    return new_contract
