from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List

from app.core.database import get_db
from app.models.all_models import ServiceContract
from app.schemas.contract import ContractCreate, ContractResponse

router = APIRouter()

@router.get("/", response_model=List[ContractResponse])
async def list_contracts(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ServiceContract))
    contracts = result.scalars().all()
    return contracts

@router.post("/", response_model=ContractResponse, status_code=201)
async def create_contract(contract_in: ContractCreate, db: AsyncSession = Depends(get_db)):
    new_contract = ServiceContract(**contract_in.model_dump())
    db.add(new_contract)
    await db.commit()
    await db.refresh(new_contract)
    return new_contract
