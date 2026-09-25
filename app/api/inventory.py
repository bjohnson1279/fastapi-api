from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.core.database import get_db
from app.models.all_models import InventoryItem, PurchaseOrder
from app.schemas.inventory import InventoryItemCreate, InventoryItem as InventoryItemSchema

router = APIRouter()

def get_current_tenant_id():
    return "00000000-0000-0000-0000-000000000000"

@router.get("/items", response_model=List[InventoryItemSchema])
def read_inventory_items(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    items = db.query(InventoryItem).offset(skip).limit(limit).all()
    return items

@router.post("/items", response_model=InventoryItemSchema)
def create_inventory_item(item: InventoryItemCreate, db: Session = Depends(get_db)):
    db_item = InventoryItem(**item.dict(), tenant_id=get_current_tenant_id())
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item
